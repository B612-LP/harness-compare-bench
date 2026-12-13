"""Check public q49 arithmetic and cross-references only; do not run archived code."""
import csv
import hashlib
import io
import json
from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CASE = 'dabstep-payments-10'
SOURCE = ROOT / '3-表现现场'
LOW = SOURCE / 'DeepSeek低档对照-2026-12-12'


def need(ok, label):
    if not ok:
        raise ValueError(label)


def read(path, digest=None):
    need(path.resolve(strict=True) == path and path.is_file(), path.name)
    b = path.read_bytes()
    need(not digest or hashlib.sha256(b).hexdigest() == digest, path.name)
    return b.decode('utf-8')


# N, V (integer cents), P and A: keep exact fractions until display.
def measures(text):
    sums = defaultdict(lambda: [0, 0, 0, 0])
    for row in csv.DictReader(io.StringIO(text)):
        cents = Decimal(row['eur_amount']) * 100
        flag = row['has_fraudulent_dispute']
        need(cents == int(cents) and flag in ('True', 'False'), 'CSV schema')
        s = sums[row['ip_country']]
        s[0] += 1
        s[1] += int(cents)
        if flag == 'True':
            s[2] += 1
            s[3] += int(cents)
    need(len(sums) == 8 and sum(x[0] for x in sums.values()) == 138236, 'population')
    return {k: dict(N=n, V=v, P=Fraction(n, count), A=Fraction(v, total))
            for k, (count, total, n, v) in sums.items()}


def main():
    d = json.loads(read(HERE/'evidence.json', '7af482290f7881b9c5e7f70be800af05e1a88e13d8a1576bf2f163145e69bb04'))
    low = json.loads(read(LOW/'scores.json', 'f731a67a26a9642f1dfdb572ac690fa31f94b58364b2dadb7b4787a8d03dbfbc'))['cases'][CASE]
    high = json.loads(read(HERE.parent/'双档同题对照-2026-12-12/high.json', '2ea97c092e54905493f0988c2aa9a48b1992a760e8cba4f3d1420c49c3890aa3'))
    need(high['matrix_sha256'] == d['matrix_sha256'], 'batch')
    hi = high['cases'][CASE]
    controls = json.loads(read(SOURCE/'双档控制证据-2026-12-13/records.json'))['cases'][CASE]
    ctl = {'low': json.loads(read(LOW/'控制证据/records.json'))[CASE], 'high': controls['high']}
    fixture = {Path(k).name: read(ROOT/k, v) for k,v in low['files_sha256'].items()}
    truth = json.loads(read(ROOT/'2-用例'/CASE/'truth.json', d['truth_sha256']))['gold']
    q = json.loads(fixture['questions.jsonl'].splitlines()[1])
    opts = d['order']
    answer = {k: f'{letter}. {k}' for letter,k in zip('ABCD', opts)}
    need(q['task_id'] == '49' and q['question'].endswith(', '.join(answer.values())), 'options')
    m = measures(fixture['payments.csv'])

    def top(key, domain=opts):
        best = max(m[k][key] for k in domain)
        winner, = [k for k in domain if m[k][key] == best]
        return winner

    need([top(k) for k in 'NVPA'] == ['NL','NL','BE','BE'] and answer[top('A')] == truth['49'], 'leaders')
    page = read(HERE/'README.md')
    for k in opts:
        print(f"{k}  N={m[k]['N']}  V=€{m[k]['V']/100:.2f}  P={100*float(m[k]['P']):.4f}%  A={100*float(m[k]['A']):.4f}%")
    selectors = {'max_N_all':top('N', m), 'max_N_options':top('N'), 'literal_NL':'NL', 'max_A_options':top('A')}
    need(d['codex_low']['answers_sha256'] == d['dsh_low']['answers_sha256'], 'identical low files')
    for product, name in [('codex','Codex'), ('dsh','DSH')]:
        first = d[product+'_low']
        for effort, label, case in [('low','低',low), ('high','高',hi)]:
            x, c, r = d[product+'_'+effort], ctl[effort][product], case['records'][product]
            need(all(x[k] == c[k] for k in ('capture_sha256','trace_sha256')), 'controls')
            need(all(x[k] == r[k] for k in ('receipt_sha256','output_sha256')), 'scores')
            need(c['effort'] == effort and c['task_sha256'] == hi['task_sha256'] and c['model_record_sha256'] == r['model_record_sha256'], 'task')
            extra = controls[effort][product]
            need(c['task_sha256'] == extra['native_task_sha256'] and c['skill_name_hits'] == c['skill_arg_hits'] == 0, 'client')
            if product == 'codex':
                need(c['turn_model'] == 'deepseek-flash' and extra['tagged_messages'] == 0, 'Codex labels')
            else:
                need(c['request_model'] == c['replay_model'] == 'deepseek-flash' and c['assistant_messages'] > 0, 'DSH labels')
                need(c['launch'] == 2 and c['prior_exit'] == -6 and c['prior_cli_events'] == 0, 'DSH startup')
            table, = [s for s in page.splitlines() if s.startswith(f'| {name} {label} |')]
            prev = 0
            for key, (start, end) in x['pairs'].items():
                need(prev < start < end <= c['trace_rows'], 'pair order')
                need(f'{start}→{end}' in (page if key.startswith('failed') else table), 'source pointer')
                prev = end
            for metric, observed in x['before'].items():
                scale = 100 if metric.endswith('_pct') else 1
                # Codex high emitted unrounded floats; others 3/4 places.
                tol = 1e-10 if product == 'codex' and effort == 'high' else 0.0005 if product == 'codex' else 0.00005
                expected = [float(m[k][metric[0]] * scale) for k in opts]
                need(len(observed) == 4 and all(abs(float(a)-b) <= tol for a,b in zip(observed, expected)), metric)
            pred = answer[selectors[x['selector']]]
            need(pred == x['tool_answer'] == x['answer'] and x['passed'] is (pred == truth['49']), 'q49')
            failed = ([] if x['passed'] else ['q49']) + ['q70','q2697']
            need(r['gates_passed'] and r['strict_same_items'] and r['failed'] == failed, 'both tracks')
            n = len(low['items']) - len(failed)
            ok = n >= low['threshold']
            need((n, int(ok)) == (r['earned'], r['reward']) and f"`{pred}`，{n}/10 {'' if ok else '未'}达标" in table, 'threshold')
            need(first['other7_sha256'] == x['other7_sha256'] and x['q70'] != truth['70'], 'other rows')
            print(name, label, x['selector'], pred, f'{n}/10', '达标' if ok else '未达标')
        changes = [k for k in ('answer','q70','q2697_row_sha256') if first[k] != x[k]]
        need(changes == (['answer','q70'] if product == 'dsh' else ['q2697_row_sha256']), 'changed rows')
    print('OK: public arithmetic and evidence links only; no raw-trace authentication.')


if __name__ == '__main__':
    main()
