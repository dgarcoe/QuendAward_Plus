// A4 landscape. Only fixed PDF syntax and locally encoded JPEGs enter the file.
window.activityPDF = async function (render) {
  const chunks = [], offsets = [0], pages = [];
  let size = 0;
  function append(value) {
    const blob = new Blob([value]);
    chunks.push(blob);
    size += blob.size;
  }
  function object(id, body, stream) {
    offsets[id] = size;
    append(id + ' 0 obj\n<< ' + body);
    if (stream) {
      append(' /Length ' + stream.size + ' >>\nstream\n');
      append(stream);
      append('\nendstream');
    } else append(' >>');
    append('\nendobj\n');
  }
  append('%PDF-1.4\n%âãÏÓ\n');
  object(1, '/Type /Catalog /Pages 2 0 R');
  await render(async canvas => {
    const jpeg = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.94));
    if (jpeg?.type !== 'image/jpeg') throw Error('JPEG encoding failed');
    const id = 3 + pages.length * 3;
    pages.push(id + ' 0 R');
    object(id, '/Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] ' +
      '/Resources << /XObject << /Img '+(id+1)+' 0 R >> >> /Contents '+(id+2)+' 0 R');
    object(id+1, '/Type /XObject /Subtype /Image /ColorSpace /DeviceRGB /BitsPerComponent 8 ' +
      '/Filter /DCTDecode /Width '+canvas.width+' /Height '+canvas.height, jpeg);
    object(id+2, '', new Blob(['q 842 0 0 595 0 0 cm /Img Do Q']));
    canvas.width = 0;
  });
  object(2, '/Type /Pages /Count '+pages.length+' /Kids ['+pages.join(' ')+']');
  const start = size;
  append('xref\n0 '+offsets.length+'\n0000000000 65535 f \n');
  for (const n of offsets.slice(1)) append(String(n).padStart(10,'0')+' 00000 n \n');
  append('trailer\n<< /Size '+offsets.length+' /Root 1 0 R >>\nstartxref\n'+start+'\n%%EOF\n');
  return new Blob(chunks, {type:'application/pdf'});
};
