import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException

from backend import server


class TrendingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        server._trending_cache.clear()

    async def test_feed_is_dynamic_cached_and_region_specific(self):
        xml = '<rss xmlns:ht="https://trends.google.com/trending/rss"><channel><item><title>Today topic</title><ht:approx_traffic>200K+</ht:approx_traffic><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'
        response = httpx.Response(200, text=xml, request=httpx.Request("GET", "https://trends.google.com"))
        client = AsyncMock()
        client.get.return_value = response
        client.__aenter__.return_value = client
        with patch.object(server.httpx, "AsyncClient", return_value=client):
            first = await server.trending_searches("us")
            second = await server.trending_searches("US")
        self.assertEqual(first, second)
        self.assertEqual(first["geo"], "US")
        self.assertEqual(first["items"][0]["title"], "Today topic")
        self.assertEqual(first["items"][0]["traffic"], "200K+")
        client.get.assert_awaited_once()

    async def test_failure_has_no_invented_static_topics(self):
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.get.side_effect = httpx.ConnectError("offline")
        with patch.object(server.httpx, "AsyncClient", return_value=client):
            with self.assertRaises(HTTPException) as error:
                await server.trending_searches("US")
        self.assertEqual(error.exception.status_code, 502)
        self.assertFalse(server._trending_cache)
        with self.assertRaises(HTTPException):
            await server.trending_searches("US/../../")
