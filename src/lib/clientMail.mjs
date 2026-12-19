const rules = [
  ['B2B', /\bb2b\b|business to business/i],
  ['B2C', /\bb2c(?:s|l)?\b|business to consumer/i],
  ['Tax reconciliation', /\b(?:recon(?:ciliation|cile)?|mismatch|gstr[\s-]*2[ab]|input tax credit|itc)\b/i],
  ['TDS', /\b(?:tds|26q|24q|form 16a?|tax deducted at source)\b/i],
  ['Return filing', /\b(?:itr(?:-?\d)?|gstr[\s-]*(?:1|3b|9)|returns?|filing)\b/i]
];
export const categories = [...rules.map(([name]) => name), 'Other / unclear'];

export function suggest(reply) {
  const latest = reply.split(/^(?:>|On .+ wrote:|From:|--+\s*Original Message)/im)[0];
  return rules.filter(([, pattern]) => pattern.test(latest)).map(([name]) => name);
}

export function indiaToday(now = new Date()) {
  return new Date(now.getTime() + 330 * 60000).toISOString().slice(0, 10);
}

export function timing(due, today = indiaToday()) {
  if (!/^\d{4}-\d\d-\d\d$/.test(due) || !Number.isFinite(Date.parse(due)) ||
      new Date(due).toISOString().slice(0, 10) !== due) return '';
  const days = (Date.parse(today) - Date.parse(due)) / 86400000;
  return days > 0 ? days + ' day' + (days === 1 ? '' : 's') + ' overdue' :
    days === 0 ? 'Due today' : 'Upcoming';
}

export function validContact(address) {
  return address.length <= 254 && /^[a-z0-9_+-]+(?:\.[a-z0-9_+-]+)*@(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}$/i.test(address);
}

export function mailLink(address, subject, body) {
  if (!validContact(address) || !body.trim() || /[\r\n]/.test(subject)) return '';
  return 'mailto:' + address.replace(/\+/g, '%2B') + '?subject=' + encodeURIComponent(subject) +
    '&body=' + encodeURIComponent(body.replace(/\r?\n/g, '\r\n'));
}
