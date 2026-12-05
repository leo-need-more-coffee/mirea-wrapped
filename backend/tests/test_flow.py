import unittest
from unittest.mock import patch

from backend.app import PulseFlow, Handler, ApiError, AUTHS


class FlowTests(unittest.TestCase):
    def flow(self, page):
        flow = PulseFlow.__new__(PulseFlow)
        flow.page = page
        flow.url = 'https://sso.mirea.ru/login?execution=email-code'
        flow.sent_password = 1
        flow.sent_code = flow.restarts = 0
        flow.cookie = lambda: None
        return flow

    def test_incidental_max_strings_do_not_skip_email_code(self):
        flow = self.flow('kcContext {"pageId":"email-code","loginAction":"https://sso.mirea.ru/code"} max-account-config skip')
        result = flow.advance()
        self.assertFalse(result['done'])
        self.assertEqual(flow.sent_code, 0)

    def test_callback_form_wins_over_context(self):
        flow = self.flow('kcContext {"pageId":"max-account-config","loginAction":"https://sso.mirea.ru/skip"}<form action="https://pulse.mirea.ru/api/mireaauth"><input name="code" value="test"></form>')
        requests = []
        def complete(request):
            requests.append(request)
            flow.cookie = lambda: 'fake-cookie'
        flow._open = complete
        self.assertTrue(flow.advance()['done'])
        self.assertEqual(requests[0].full_url, 'https://pulse.mirea.ru/api/mireaauth')

    def test_build_failure_preserves_session_for_retry(self):
        handler = Handler.__new__(Handler)
        handler.reply = lambda value: None
        AUTHS['test-token'] = {'cookie': 'fake-cookie'}
        try:
            with patch('backend.app.build_wrapped', side_effect=ApiError('temporary')):
                with self.assertRaises(ApiError):
                    handler.wrapped({'authToken': 'test-token'})
            self.assertIn('test-token', AUTHS)
            with patch('backend.app.build_wrapped', return_value={'year': 2026}):
                handler.wrapped({'authToken': 'test-token'})
            self.assertNotIn('test-token', AUTHS)
        finally:
            AUTHS.pop('test-token', None)


if __name__ == '__main__':
    unittest.main()
