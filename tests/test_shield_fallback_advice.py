"""Exercise user-facing Shield fallback decisions without a database or model call."""
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from app.ai.common.runner import AIOutputError
from app.backend.http.shield import analyze_with_fallback
from app.backend.wallet.decisions import ai_report


CORPUS = Path(__file__).resolve().parents[1] / 'eval/corpora/shield_frozen_20261202.json'


class ShieldFallbackAdviceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.adapter = SimpleNamespace(client=SimpleNamespace(ensure_ready=Mock()),
                                       analyze_report=AsyncMock(side_effect=AIOutputError('invalid output')))

    async def test_all_three_model_failures_warn_and_keep_the_unresolved_receiver(self):
        cases = {row['case_id']: row for row in json.loads(CORPUS.read_text(encoding='utf-8'))}
        for case_id in ('FROZEN-010', 'FROZEN-018', 'FROZEN-028'):
            with self.subTest(case_id=case_id):
                row = cases[case_id]
                result = await analyze_with_fallback(self.adapter, row['text'])
                self.assertEqual(result['mode'], 'rules_fallback')
                self.assertIn(result['verdict'], {'suspicious', 'scam'})
                self.assertNotIn('có vẻ an toàn', result['advice'].casefold())
                self.assertIn(row['account'], [r['number'] for r in result['unresolved_receivers']])
                self.assertEqual(result['canonical_indicators'], [])
                self.assertEqual(result['reporter_is_victim'], row['label'] == 'victim')

    async def test_wallet_victim_gets_recovery_guidance(self):
        text = 'Sau khi tôi bị lừa mua bàn học, người bán xóa bài và chặn tôi.'
        result = await ai_report(SimpleNamespace(adapter=self.adapter), text, verified=False)
        self.assertEqual(result['mode'], 'luật (AI lỗi)')
        self.assertTrue(result['reporter_is_victim'])
        self.assertIn(result['verdict'], {'suspicious', 'scam'})
        advice = result['advice'].casefold()
        self.assertRegex(advice, r'biên lai|chứng từ|bằng chứng|chứng cứ')
        self.assertRegex(advice, r'ngân hàng|ví điện tử|đơn vị cung cấp ví')

    async def test_upfront_deposit_to_unlock_commission_is_flagged_without_a_receiver_number(self):
        text = 'Muốn rút hoa hồng thì bạn phải nạp thêm tiền vào hệ thống trước, sau đó mới nhận được tiền.'
        result = await analyze_with_fallback(self.adapter, text)
        self.assertIn(result['verdict'], {'suspicious', 'scam'})
        self.assertFalse(result['reporter_is_victim'])
        self.assertNotIn('có vẻ an toàn', result['advice'].casefold())

    async def test_neutral_payouts_denials_and_educational_quotes_do_not_become_victim_reports(self):
        messages = (
            'Hoa hồng tháng này đã được cộng. Bạn có thể rút tiền về tài khoản đã đăng ký.',
            'Nhân viên không cần nạp thêm tiền để rút hoa hồng đã có trong ứng dụng.',
            'Tôi không bị lừa, tôi chưa mất tiền. Tôi chỉ muốn đọc hướng dẫn.',
            'Nếu tôi bị lừa thì nên báo ở đâu? Tôi đang tìm hiểu để phòng tránh.',
            'Tài liệu dùng câu “tôi bị lừa” làm ví dụ minh họa cho bài tập đọc hiểu.',
        )
        for text in messages:
            with self.subTest(text=text):
                result = await analyze_with_fallback(self.adapter, text)
                self.assertFalse(result['reporter_is_victim'])
                self.assertEqual(result['verdict'], 'inconclusive')


if __name__ == '__main__':
    unittest.main()
