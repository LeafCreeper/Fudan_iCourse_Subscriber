import re
import unittest
from email import policy
from email.parser import Parser
from unittest.mock import patch

from src.api.emailer import Emailer, _md_to_html


class EmailMathLayoutTests(unittest.TestCase):
    def test_message_keeps_inline_alignment_and_scales_block_images(self):
        formula = r'令 $x_i$ 为观测值。' + '\n\n' + r'$$\sum_{i=1}^n x_i$$'
        with patch('src.api.emailer.smtplib.SMTP_SSL') as smtp:
            emailer = Emailer()
            emailer.sender = 'sender@example.invalid'
            emailer.receiver = 'recipient@example.invalid'
            sent = emailer.send([{
                'course_title': '数学测试', 'sub_title': '排版测试',
                'date': '2026-12-09', 'summary': formula,
            }])
            self.assertTrue(sent)
            sendmail = smtp.return_value.__enter__.return_value.sendmail
            sendmail.assert_called_once()
            raw = sendmail.call_args.args[2]

        message = Parser(policy=policy.default).parsestr(raw)
        html = message.get_body(preferencelist=('html',)).get_content()
        self.assertIn('vertical-align:-3px', html)
        self.assertIn('max-width:100%;height:auto;', html)
        self.assertNotIn('codecogs', html)
        image_parts = [part for part in message.walk()
                       if part.get_content_type() == 'image/png']
        self.assertEqual(len(image_parts), 2)
        self.assertCountEqual(re.findall(r'src="cid:([^"]+)"', html),
                              [part['Content-ID'].strip('<>') for part in image_parts])
        for part in image_parts:
            self.assertTrue(part.get_payload(decode=True).startswith(b'\x89PNG\r\n\x1a\n'))

    def test_bad_commands_fall_back_without_breaking_valid_neighbors(self):
        text = r'未知命令 $\thisCommandDoesNotExist{x}$；缺参数 $\frac{a}$；正常 $x_i$。'
        html = _md_to_html(text)
        self.assertIn(r'<code>\thisCommandDoesNotExist{x}</code>', html)
        self.assertIn(r'<code>\frac{a}</code>', html)
        self.assertEqual(html.count('data:image/png;base64,'), 1)
