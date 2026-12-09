import unittest

import httpx

from mock_modrinth import response
from modbackport.modrinth import lookup


def handle(request: httpx.Request) -> httpx.Response:
    status, payload, headers = response(request.url.raw_path.decode())
    return httpx.Response(status, json=payload, headers=headers)


class ModrinthTests(unittest.TestCase):
    transport = httpx.MockTransport(handle)

    def test_stable_prerelease_and_source_labels(self):
        lookup_result = lookup("testmod", transport=self.transport)
        self.assertEqual(lookup_result.status, "found")
        self.assertEqual(lookup_result.match_method, "user_selected")
        self.assertEqual([version.channel for version in lookup_result.versions], ["release", "alpha", "beta"])
        self.assertTrue(lookup_result.versions[0].files[0].primary)

    def test_lookup_outcomes_and_rate_limiting(self):
        self.assertEqual(lookup("other", transport=self.transport).status, "not_found_on_modrinth")
        self.assertEqual(lookup("missing", transport=self.transport).status, "identity_unknown")
        self.assertEqual(lookup("unavailable", transport=self.transport).status, "unavailable")
        throttled = lookup("limited", transport=self.transport)
        self.assertEqual((throttled.status, throttled.reason, throttled.retry_after), ("unavailable", "rate_limited", 23))

    def test_explicit_hash_lookup(self):
        self.assertEqual(lookup(sha512="a" * 128, transport=self.transport).match_method, "file_hash")
        self.assertEqual(lookup(sha512="b" * 128, transport=self.transport).reason, "hash_not_found")
        self.assertEqual(lookup(transport=self.transport).reason, "project_not_specified")


if __name__ == "__main__":
    unittest.main()
