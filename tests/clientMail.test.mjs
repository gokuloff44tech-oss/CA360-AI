import { strict as assert } from 'node:assert';
import { suggest, timing, indiaToday, mailLink, validContact } from '../src/lib/clientMail.mjs';

assert.equal(indiaToday(new Date('2026-12-19T18:30:00Z')), '2026-12-20');
assert.equal(timing('2026-12-18','2026-12-19'), '1 day overdue');
assert.equal(timing('2026-02-29','2026-03-01'), '');
assert.equal(timing('2026-12-19','2026-12-19'), 'Due today');
assert.equal(timing('2026-12-20','2026-12-19'), 'Upcoming');
assert.deepEqual(suggest('B2B and B2CS sales'), ['B2B','B2C']);
assert.deepEqual(suggest('GSTR-2B mismatch and GSTR-3B'), ['Tax reconciliation','Return filing']);
assert.deepEqual(suggest('TDS Form 16A\nOn Monday Pat wrote:\nB2B'), ['TDS']);
assert.deepEqual(suggest('TDR\n> B2C'), []);
assert.deepEqual(suggest('see file'), []);
assert.equal(validContact('a@demo.org,b@demo.org'), false);
assert.equal(mailLink('a@demo.org?bcc=other@demo.org','FY','test'), '');
assert.equal(mailLink('a@demo.org','FY\nbcc:x','test'), '');
assert.equal(mailLink('a+b@demo.org','FY','A&B\nC'), 'mailto:a%2Bb@demo.org?subject=FY&body=A%26B%0D%0AC');
