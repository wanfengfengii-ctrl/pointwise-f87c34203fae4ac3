"""独立试校班：临时稿发行、退档、断联固定与跨纸依据拒绝。

场景与断言对应 TRIAL.md《班次演练》：
40 mm 原纸反面蓝版显示距左 28 mm（纸坐标 12 mm）；断联形成待交批；
换发常规稿 r2 后、受理任何批次前退下 trial-1；跨纸/串领/改位整批 409；
A 原批收下蓝 12 mm 来自 trial-1，刷新后补办红 10 mm 来自 r2，
两色齐备签样，重开带班台与工位后出处和位置一致。
"""
import json
from copy import deepcopy
from pathlib import Path
import unittest

from tests.support import Workday, expect, request, summarize

TRIAL_SCENE = json.loads(
    (Path(__file__).resolve().parents[1] / 'samples' / 'trial.json').read_text(encoding='utf-8'))


class TrialDrillTests(unittest.TestCase):
    def setUp(self):
        self.day = self.enterContext(Workday())

    def register_and_publish_trial(self, class_id='trial'):
        day = self.day
        for sheet in TRIAL_SCENE['sheets']:
            day.api('/register', body={'class_id': class_id,
                                       'sheet_id': sheet['sheet_id'],
                                       'width': sheet['width']})
        published = day.api('/publish', body={**TRIAL_SCENE['trial_draft'], 'class_id': class_id})
        self.assertTrue(published['draft']['temporary'])
        self.assertFalse(published['draft']['retired'])
        self.assertEqual({'red': 8, 'blue': 12}, published['draft']['positions'])
        return published

    def test_trial_drill_end_to_end(self):
        day = self.day
        self.register_and_publish_trial()

        issue_a = day.issue('A', class_id='trial')
        issue_b = day.issue('B', class_id='trial')
        self.assertEqual('issue-1', issue_a)
        self.assertEqual('issue-2', issue_b)
        material_a = day.api('/issue', query={'class_id': 'trial', 'issue_id': issue_a})
        self.assertEqual('trial-1', material_a['revision_id'])
        self.assertTrue(material_a['revision']['temporary'])

        # 断联工位：A 的反面页蓝版显示距左 28 mm，即纸坐标 12 mm。
        day.link.disconnect()
        back_a = day.view(issue_a, class_id='trial', side='back')
        self.assertEqual('trial-1', back_a.nodes['sample']['data-revision'])
        self.assertEqual((12, 28), back_a.positions('blue'))
        pinned = day.action(back_a, 'blue', 'pin')
        self.assertEqual({'red': ['unhandled', 8, 'trial-1'],
                         'blue': ['pin', 12, 'trial-1']}, pinned.result('working'))

        # 回交形成待交批；断联返回 503，待交记录留在工位库。
        waiting = day.submit(pinned, 'handoff', status=503)
        self.assertEqual('1', waiting.nodes['sample']['data-pending'])
        a_batch = day.link.last_batch()
        self.assertEqual(('trial', 'A', issue_a),
                         (a_batch['class_id'], a_batch['sheet_id'], a_batch['issue_id']))
        self.assertEqual(1, len(a_batch['operations']))
        blue_op = a_batch['operations'][0]
        self.assertEqual(('blue', 'pin', 12),
                         (blue_op['color'], blue_op['kind'], blue_op['paper_mm']))
        self.assertEqual({'version': 1, 'side': 'back', 'revision_id': 'trial-1',
                          'view_mm': 28, 'source_revision': 'trial-1', 'pin_ref': None},
                         blue_op['view'])

        # 工位重开后待交状态与原批仍可找回。
        day.restart_station()
        reopened = day.view(issue_a, class_id='trial')
        self.assertEqual('back', reopened.nodes['sample']['data-side'])
        self.assertEqual('1', reopened.nodes['sample']['data-pending'])

        # 带班发布替换常规稿 r2，随后在本班未受理任何批次时退下 trial-1。
        replacement = day.api('/publish',
                             body={**TRIAL_SCENE['replacement'], 'class_id': 'trial'})
        self.assertEqual('r2', replacement['draft']['revision_id'])
        self.assertFalse(replacement['draft']['temporary'])
        retired = day.api('/retire', body={'class_id': 'trial', 'revision_id': 'trial-1'})
        self.assertEqual({'class_id': 'trial', 'revision_id': 'trial-1', 'status': 'retired'},
                         retired)

        # 旧稿与两张旧领件都不可取回；按稿号能分清已退档与从未发行；现行稿仍可查。
        retired_error = day.api('/revision',
                                query={'class_id': 'trial', 'revision_id': 'trial-1'}, status=409)
        self.assertIn('退档', retired_error['error'])
        day.api('/revision', query={'class_id': 'trial', 'revision_id': 'ghost'}, status=404)
        day.api('/issue', query={'class_id': 'trial', 'issue_id': issue_a}, status=409)
        day.api('/issue', query={'class_id': 'trial', 'issue_id': issue_b}, status=409)
        self.assertEqual('r2', day.api('/current', query={'class_id': 'trial'})['revision_id'])
        html_blocked = expect(409, request(day.desk, '/revision',
                                           query={'class_id': 'trial', 'revision_id': 'trial-1'}))
        self.assertIn('已退档', html_blocked.text)
        retire_page = expect(200, request(day.desk, '/retire',
                                          fields={'class_id': 'trial', 'revision_id': 'trial-1'}))
        # 重复办理同一退档仍回显 retired（退档状态持久）。
        self.assertIn('retired', retire_page.text)

        # 恢复连接。串纸/串领/串色/改位（含把 B 的同值蓝依据换进 A 批）整批 409，
        # 不添原执、不改正式结果。
        day.link.reconnect()
        mutations = [
            ('cross-sheet-basis', lambda op: (op.update(issue_id=issue_b, sheet_id='B'))),
            ('cross-color', lambda op: op.update(color='red')),
            ('tamper-paper-mm', lambda op: op.update(paper_mm=11)),
            ('tamper-view-point', lambda op: op['view'].update(view_mm=27)),
            ('tamper-side', lambda op: op['view'].update(side='front')),
        ]
        for name, mutate in mutations:
            with self.subTest(mutation=name):
                bad = deepcopy(a_batch)
                mutate(bad['operations'][0])
                error = day.api('/handoff', body=bad, status=409)
                self.assertIn('退回', error['error'])
                day.api('/receipt', query={'batch_id': a_batch['batch_id']}, status=404)
        formal_a_before = day.formal('A', class_id='trial')
        self.assertIsNone(formal_a_before['colors']['blue']['paper_mm'])
        self.assertIsNone(formal_a_before['colors']['red']['paper_mm'])

        # A 的原批可收下蓝 12 mm（trial-1）；丢掉成功回包后，同库重开两台复领原执。
        day.link.drop_reply.set()
        lost = day.submit(reopened, 'handoff', status=503)
        self.assertEqual('1', lost.nodes['sample']['data-pending'])
        self.assertEqual(a_batch, day.link.last_batch())
        receipt_a = day.api('/receipt', query={'batch_id': a_batch['batch_id']})
        self.assertEqual('receipt-1', receipt_a['receipt_id'])
        self.assertEqual({'mode': 'pin', 'paper_mm': 12, 'source_revision': 'trial-1'},
                         {key: receipt_a['formal']['colors']['blue'][key]
                          for key in ('mode', 'paper_mm', 'source_revision')})
        self.assertIsNone(receipt_a['formal']['colors']['red']['paper_mm'])
        html_receipt = expect(200, request(day.desk, '/receipt',
                                           query={'batch_id': a_batch['batch_id']}))
        self.assertIn('受理原执', html_receipt.text)

        day.restart_station()
        day.restart_desk()
        again = day.view(issue_a, class_id='trial')
        self.assertEqual('1', again.nodes['sample']['data-pending'])
        resent = day.submit(again, 'handoff')
        self.assertEqual(receipt_a['receipt_id'], resent.nodes['receipt']['data-receipt'])
        self.assertEqual('0', resent.nodes['sample']['data-pending'])
        self.assertEqual({'red': ['unhandled', None, None],
                          'blue': ['pin', 12, 'trial-1']}, resent.result('formal'))
        # 重开带班台后退档状态与原执仍在。
        day.api('/revision', query={'class_id': 'trial', 'revision_id': 'trial-1'}, status=409)
        self.assertEqual(receipt_a,
                         day.api('/receipt', query={'batch_id': a_batch['batch_id']}))

        # 刷新 A 的工位页，按新版 r2 补办红版跟版。
        refreshed = day.submit(resent, 'refresh')
        self.assertEqual('r2', refreshed.nodes['sample']['data-revision'])
        self.assertEqual({'red': ['unhandled', 10, 'r2'],
                          'blue': ['pin', 12, 'trial-1']}, refreshed.result('working'))
        red_page = day.action(refreshed, 'red', 'follow')
        self.assertEqual({'red': ['follow', 10, 'r2'],
                          'blue': ['pin', 12, 'trial-1']}, red_page.result('working'))
        accepted = day.submit(red_page, 'handoff')
        expected = {'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'trial-1']}
        self.assertEqual(expected, accepted.result('formal'))

        # 两色齐备后沿原入口签样；逐色实位与稿源符合演练预期。
        proof = day.seal('A', class_id='trial')
        self.assertEqual('proof-1', proof['proof_id'])
        self.assertEqual(expected, summarize(proof))
        lines = {line['color']: line for line in proof['lines']}
        self.assertEqual(('back', 28, 'trial-1'),
                         (lines['blue']['evidence']['side'],
                          lines['blue']['evidence']['view_mm'],
                          lines['blue']['source_revision']))
        self.assertEqual(('back', 30, 'r2'),
                         (lines['red']['evidence']['side'],
                          lines['red']['evidence']['view_mm'],
                          lines['red']['source_revision']))
        self.assertEqual(proof, day.read(proof['proof_id']))

        # 再开库查询同一签样号，两条出处和位置一致；B 未获得 A 蓝版的首交资格。
        day.restart_desk()
        reread = day.read(proof['proof_id'])
        self.assertEqual(proof, reread)
        self.assertEqual(expected, summarize(reread))
        formal_b = day.formal('B', class_id='trial')
        self.assertEqual('unhandled', formal_b['colors']['blue']['mode'])
        self.assertIsNone(formal_b['colors']['blue']['paper_mm'])

        # 工位重开后仍可续办并看到核收投影。
        day.restart_station()
        final_page = day.view(issue_a, class_id='trial')
        self.assertEqual('0', final_page.nodes['sample']['data-pending'])
        self.assertEqual(expected, final_page.result('formal'))


class TrialRetireGuardTests(unittest.TestCase):
    def setUp(self):
        self.day = self.enterContext(Workday())

    def publish_temp(self, class_id, temp_id='t1', *, sheets=('A',)):
        day = self.day
        for sheet_id in sheets:
            day.api('/register', body={'class_id': class_id, 'sheet_id': sheet_id, 'width': 40})
        day.api('/publish', body={'class_id': class_id, 'revision_id': temp_id,
                                  'red': 8, 'blue': 12, 'temporary': True})

    def test_retire_guards_and_status_distinction(self):
        day = self.day
        c = 'trial-guard'
        self.publish_temp(c)
        old_issue = day.issue('A', class_id=c)
        self.assertEqual('t1', day.api('/issue',
                                       query={'class_id': c, 'issue_id': old_issue})['revision_id'])

        # 临时稿仍是现行稿 → 409，且状态不变。
        current_conflict = day.api('/retire', body={'class_id': c, 'revision_id': 't1'}, status=409)
        self.assertIn('现行稿', current_conflict['error'])
        self.assertTrue(day.api('/revision', query={'class_id': c, 'revision_id': 't1'})['temporary'])

        # 未知稿号 → 404（与已退档的 409 区分）。
        day.api('/retire', body={'class_id': c, 'revision_id': 'ghost'}, status=404)

        # 换发常规稿后，退常规稿 → 409。
        day.api('/publish', body={'class_id': c, 'revision_id': 'r2', 'red': 10, 'blue': 15})
        regular_conflict = day.api('/retire', body={'class_id': c, 'revision_id': 'r2'}, status=409)
        self.assertIn('常规稿', regular_conflict['error'])

        # 成功退档：JSON 恰为约定三字段；重复办理幂等回显 retired。
        ok = day.api('/retire', body={'class_id': c, 'revision_id': 't1'})
        self.assertEqual({'class_id': c, 'revision_id': 't1', 'status': 'retired'}, ok)
        again = day.api('/retire', body={'class_id': c, 'revision_id': 't1'})
        self.assertEqual('retired', again['status'])

        # 旧稿与旧领件 409 并说明已退档；新领取走现行常规稿。
        day.api('/revision', query={'class_id': c, 'revision_id': 't1'}, status=409)
        day.api('/issue', query={'class_id': c, 'issue_id': old_issue}, status=409)
        new_issue = day.issue('A', class_id=c)
        material = day.api('/issue', query={'class_id': c, 'issue_id': new_issue})
        self.assertEqual('r2', material['revision_id'])
        self.assertFalse(material['revision']['temporary'])
        self.assertEqual('r2', day.api('/current', query={'class_id': c})['revision_id'])

    def test_accepted_batch_blocks_retire_and_keeps_draft(self):
        day = self.day
        c = 'trial-busy'
        self.publish_temp(c)
        issue = day.issue('A', class_id=c)
        page = day.action(day.view(issue, class_id=c, side='back'), 'blue', 'pin')
        day.submit(page, 'handoff')
        day.api('/publish', body={'class_id': c, 'revision_id': 'r2', 'red': 10, 'blue': 15})
        blocked = day.api('/retire', body={'class_id': c, 'revision_id': 't1'}, status=409)
        self.assertIn('受理回交', blocked['error'])
        draft = day.api('/revision', query={'class_id': c, 'revision_id': 't1'})
        self.assertEqual(12, draft['positions']['blue'])
        self.assertTrue(draft['temporary'])
        self.assertFalse(draft['retired'])


class TrialPublishWebTests(unittest.TestCase):
    def setUp(self):
        self.day = self.enterContext(Workday())

    def test_form_temporary_flag_one_temp_limit_and_web_pages(self):
        day = self.day
        c = 'trial-form'
        day.api('/register', body={'class_id': c, 'sheet_id': 'A', 'width': 40})
        code, draft_response = request(day.desk, '/publish', fields={
            'class_id': c, 'revision_id': 't1', 'red': '8', 'blue': '12',
            'temporary': 'true'}, want_json=True)
        self.assertEqual(200, code)
        self.assertTrue(draft_response['draft']['temporary'])

        # 一个试校班只能发行一份临时稿（新稿号也不行）。
        duplicate = day.api('/publish', body={'class_id': c, 'revision_id': 't2',
                                             'red': 1, 'blue': 2, 'temporary': True}, status=409)
        self.assertIn('只能发行一份临时稿', duplicate['error'])

        # 常规发行不带 temporary，照常成为现行稿。
        regular = day.api('/publish', body={'class_id': c, 'revision_id': 'r2',
                                            'red': 10, 'blue': 15})
        self.assertFalse(regular['draft']['temporary'])

        home = expect(200, request(day.desk, '/'))
        self.assertIn('action="/retire"', home.text)
        self.assertIn('name="temporary" value="true"', home.text)
        retire_page = expect(200, request(day.desk, '/retire',
                                         fields={'class_id': c, 'revision_id': 't1'}))
        self.assertIn('临时稿已退档', retire_page.text)
        self.assertIn('retired', retire_page.text)

        # 浏览器勾选复选框等价于表单字段 temporary=true：再开一个班走完整表单发行。
        c2 = 'trial-checkbox'
        day.api('/register', body={'class_id': c2, 'sheet_id': 'A', 'width': 40})
        code, checkbox_response = request(day.desk, '/publish', fields={
            'class_id': c2, 'revision_id': 't1', 'red': '8', 'blue': '12',
            'temporary': 'true'}, want_json=True)
        self.assertEqual(200, code)
        self.assertTrue(checkbox_response['draft']['temporary'])


class TrialCrossEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.day = self.enterContext(Workday())

    def test_cross_sheet_receipt_reference_rejected_then_own_batch_accepted(self):
        day = self.day
        c = 'trial-cross'
        for sheet_id in ('A', 'B'):
            day.api('/register', body={'class_id': c, 'sheet_id': sheet_id, 'width': 40})
        day.api('/publish', body={'class_id': c, 'revision_id': 'trial-1',
                                  'red': 8, 'blue': 12, 'temporary': True})
        issue_a = day.issue('A', class_id=c)
        issue_b = day.issue('B', class_id=c)

        # B 在自己的反面页固定同值蓝版并合格回交，形成 B 的正式原执。
        b_page = day.action(day.view(issue_b, class_id=c, side='back'), 'blue', 'pin')
        day.submit(b_page, 'handoff')
        b_batch = day.link.last_batch()
        b_receipt = day.api('/receipt', query={'batch_id': b_batch['batch_id']})
        b_number = b_receipt['formal']['receipt_number']
        self.assertEqual('B', b_receipt['formal']['sheet_id'])

        # A 也在反面固定蓝版；断联回交留下 A 的待交原批。
        a_pinned = day.action(day.view(issue_a, class_id=c, side='back'), 'blue', 'pin')
        day.link.disconnect()
        a_waiting = day.submit(a_pinned, 'handoff', status=503)
        a_batch = day.link.last_batch()
        day.link.reconnect()

        # 把 B 的正式固定依据（receipt 引用）塞进 A 的回交 → 409，A 无原执。
        cross = deepcopy(a_batch)
        cross['operations'][0]['view']['pin_ref'] = {'kind': 'receipt', 'number': b_number}
        day.api('/handoff', body=cross, status=409)
        day.api('/receipt', query={'batch_id': a_batch['batch_id']}, status=404)
        self.assertIsNone(day.formal('A', class_id=c)['colors']['blue']['paper_mm'])

        # A 自己的原批同号同参复领，正常受理蓝 12 mm / trial-1。
        accepted = day.submit(a_waiting, 'handoff')
        a_receipt = day.api('/receipt', query={'batch_id': a_batch['batch_id']})
        self.assertEqual(a_receipt['receipt_id'], accepted.nodes['receipt']['data-receipt'])
        self.assertEqual({'blue': ['pin', 12, 'trial-1']},
                         {'blue': accepted.result('formal')['blue']})
        formal_a = day.formal('A', class_id=c)
        self.assertEqual(12, formal_a['colors']['blue']['paper_mm'])
        self.assertEqual('trial-1', formal_a['colors']['blue']['source_revision'])
        # B 的正式事实仍只属于 B。
        formal_b = day.formal('B', class_id=c)
        self.assertEqual(12, formal_b['colors']['blue']['paper_mm'])
        self.assertEqual(b_receipt['receipt_id'],
                         day.api('/receipt', query={'batch_id': b_batch['batch_id']})['receipt_id'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
