"""Short-lived Telnet connections. Never retry a DX command automatically."""
import re
import socket
import time


class ClusterError(Exception):
    pass


class TelnetReader:
    def __init__(self, sock, deadline):
        self.sock, self.deadline = sock, deadline
        self.state = 'text'
        self.command = None

    def read_prompt(self):
        data = bytearray()
        while len(data) < 16384:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            self.sock.settimeout(remaining)
            chunk = self.sock.recv(2048)
            if not chunk:
                raise ClusterError('El clúster cerró la conexión.')
            for byte in chunk:
                if self.state == 'text':
                    if byte == 255:
                        self.state = 'iac'
                    else:
                        data.append(byte)
                elif self.state == 'iac':
                    if byte in (251, 252, 253, 254):
                        self.command, self.state = byte, 'option'
                    elif byte == 250:
                        self.state = 'sub'
                    else:
                        self.state = 'text'
                elif self.state == 'option':
                    if self.command in (251, 253):
                        self.sock.sendall(bytes([255, 254 if self.command == 251 else 252, byte]))
                    self.state = 'text'
                elif self.state == 'sub':
                    if byte == 255:
                        self.state = 'sub_iac'
                elif self.state == 'sub_iac':
                    self.state = 'text' if byte == 240 else 'sub'
            text = data.decode('ascii', errors='replace')
            if re.search(r'(?:login|call(?:sign)?|password)\s*:\s*$|>\s*$', text, re.I):
                return text
        raise ClusterError('Respuesta del clúster demasiado larga.')


def classify_reply(spot, response):
    """Treat an echo or prompt without an explicit confirmation as uncertain."""
    if re.search(r'invalid|denied|fail|sorry|not allowed|error|duplicate|not permitted|not authorized', response, re.I):
        return 'failed', 'El clúster rechazó el spot. Revisa los datos y permisos del spotter.'
    # A prompt or echoed command alone does not prove acceptance.
    matching_spot = re.search(
        rf'DX de\s+{re.escape(spot.spotter)}\s*:\s*{re.escape(f"{spot.frequency:.1f}")}\s+{re.escape(spot.spotted)}\b', response, re.I)
    if matching_spot or re.search(r'\bspot\s+(?:added|accepted|sent)\b', response, re.I):
        return 'confirmed', 'El clúster confirmó el spot.'
    return 'unknown', 'Comando enviado, sin confirmación explícita. Comprueba el clúster antes de repetir.'


def send_spot(config, spot, password=''):
    """Return confirmed/failed/unknown; a timeout after DX is not a rejection."""
    sent = False
    deadline = time.monotonic() + 12
    try:
        with socket.create_connection((config.host, config.port), timeout=4) as sock:
            reader = TelnetReader(sock, deadline)
            reader.read_prompt()
            sock.sendall((spot.spotter + '\r\n').encode('ascii'))
            response = reader.read_prompt()
            if re.search(r'password\s*:\s*$', response, re.I):
                if not password:
                    raise ClusterError('El clúster requiere una contraseña para este spotter.')
                sock.sendall((password + '\r\n').encode('ascii'))
                response = reader.read_prompt()
            if not response.rstrip().endswith('>') or re.search(r'invalid|denied|fail|sorry|not allowed|not registered|password\s*:|login\s*:', response, re.I):
                raise ClusterError('El clúster no permitió iniciar sesión con ese spotter.')
            command = f'DX {spot.frequency:.1f} {spot.spotted} {spot.comment}'.rstrip()
            # sendall can fail after a partial write: the delivery is then uncertain.
            sent = True
            sock.sendall((command + '\r\n').encode('ascii'))
            response = reader.read_prompt()
            return classify_reply(spot, response)
    except (OSError, ClusterError, UnicodeError) as exc:
        if sent:
            return 'unknown', 'Envío sin confirmar. Comprueba el clúster antes de repetir.'
        if isinstance(exc, ClusterError):
            return 'failed', str(exc)
        return 'failed', 'No se pudo conectar o iniciar sesión en el clúster.'
