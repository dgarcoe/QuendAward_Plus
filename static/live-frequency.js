// kHz. Broad ADIF ranges match coordination/adif.py. Regional guidance is advisory.
// https://www.iaru-r1.org/wp-content/uploads/2021/06/hf_r1_bandplan.pdf
const liveFrequency = (() => {
  // ADIF low/high, regional low/high, end of CW segment, start of usual SSB.
  const ranges = {
    '160m':[1800,2000,1810,1850,1838,1843],
    '80m':[3500,4000,3500,3800,3570,3600],
    '60m':[5060,5450,5351.5,5366.5,5354,5354],
    '40m':[7000,7300,7000,7200,7040,7060],
    '30m':[10100,10150,10100,10150,10130,Infinity],
    '20m':[14000,14350,14000,14350,14070,14112],
    '17m':[18068,18168,18068,18168,18095,18120],
    '15m':[21000,21450,21000,21450,21070,21151],
    '12m':[24890,24990,24890,24990,24915,24940],
    '10m':[28000,29700,28000,29700,28070,28300],
    '8m':[40000,45000], '6m':[50000,54000,50000,52000],
    '2m':[144000,148000,144000,146000], '70cm':[420000,450000,430000,440000]
  };
  return (value, band, mode) => {
    const raw = value.trim().replace(',', '.');
    if (!raw) return {mhz:''};
    const f = Number(raw);
    if (!/^\d{1,10}(?:\.\d{1,3})?$/.test(raw) || !f) return {error:'format'};
    const mhz = (f / 1000).toFixed(6);
    if (band === 'SAT' || !ranges[band]) return {mhz,warning:'unknown'};
    const [min,max,low,high,cw,ssb] = ranges[band];
    if (f < min || f > max) {
      const match = Object.keys(ranges).find(b => f >= ranges[b][0] && f <= ranges[b][1]);
      return {error:'band',hint:(match ? match+' ≠ ' : '')+band+' ('+min+'–'+max+' kHz)'};
    }
    if (!low) return {mhz,warning:'unknown'};
    if (f < low || f >= high) return {mhz,warning:'region',hint:low+'–'+high+' kHz'};
    if (mode === 'CW' && f >= cw) return {mhz,warning:'cw',hint:low+'–'+cw+' kHz'};
    if (mode === 'SSB' && (f < ssb || (band === '60m' && f >= 5366)))
      return {mhz,warning:'mode',hint:mode};
    if (mode !== 'CW' && f < cw) return {mhz,warning:'mode',hint:mode+' · CW '+low+'–'+cw+' kHz'};
    return {mhz};
  };
})();
if (typeof module !== 'undefined') module.exports = liveFrequency;
