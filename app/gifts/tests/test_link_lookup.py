"""Reading a gift from its link: what a page gives, and what is never opened.

The pages here are written by hand in the shapes shops publish. Nothing in
these tests goes out to the internet.
"""

import contextlib
import gzip
import json
import socket
import threading
import time
from decimal import Decimal
from unittest import TestCase, mock

from gifts import link_lookup
from gifts.link_lookup import (
    LookupFailed,
    fetch_photo,
    image_type,
    is_public,
    look_up,
    read_page,
)
from gifts.tests.harness import JPEG

PAGE = "https://shop.example/products/kettle"


def json_ld(data: object) -> str:
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def product(**fields) -> dict:
    return {"@context": "https://schema.org", "@type": "Product", **fields}


def offer(price: object, currency: str = "USD", **fields) -> dict:
    return {"@type": "Offer", "price": price, "priceCurrency": currency, **fields}


class ReadPageTests(TestCase):
    def read(self, html: str, url: str = PAGE):
        return read_page(f"<html><head>{html}</head></html>", url, asked_url=url)

    def test_product_data(self) -> None:
        found = self.read(
            json_ld(
                product(
                    name="Pour-over   kettle &amp; stand",
                    image=["/img/kettle.jpg", "http://cdn.example/two.jpg"],
                    offers=offer("48.5"),
                )
            )
        )
        self.assertEqual(found.name, "Pour-over kettle & stand")
        self.assertEqual(found.price, "48.50")
        self.assertEqual(
            found.images,
            ("https://shop.example/img/kettle.jpg", "https://cdn.example/two.jpg"),
        )

    def test_product_inside_a_graph(self) -> None:
        found = self.read(
            json_ld(
                {
                    "@graph": [
                        {"@type": "WebSite", "name": "Shop"},
                        product(
                            **{"@type": ["Product", "Thing"]},
                            name="Kettle",
                            image={"@type": "ImageObject", "url": "https://c.example/k.png"},
                            offers=[offer("1,299.00")],
                        ),
                    ]
                }
            )
        )
        self.assertEqual((found.name, found.price), ("Kettle", "1299.00"))
        self.assertEqual(found.images, ("https://c.example/k.png",))

    def test_a_range_of_prices_shows_the_lowest(self) -> None:
        aggregate = {
            "@type": "AggregateOffer",
            "lowPrice": 20,
            "highPrice": "35.00",
            "priceCurrency": "USD",
        }
        self.assertEqual(
            self.read(json_ld(product(name="Mug", offers=aggregate))).price,
            "from 20.00",
        )

    def test_the_version_in_the_link_sets_the_price(self) -> None:
        group = {
            "@type": "ProductGroup",
            "name": "Vest",
            "hasVariant": [
                product(name="S", offers=offer("80", url=f"{PAGE}?variant=1")),
                product(name="L", offers=offer("95", url=f"{PAGE}?variant=2")),
            ],
        }
        self.assertEqual(self.read(json_ld(group)).price, "from 80.00")
        self.assertEqual(self.read(json_ld(group), f"{PAGE}?variant=2").price, "95.00")

    def test_the_crossed_out_price_is_skipped(self) -> None:
        offers = {
            "@type": "Offer",
            "priceSpecification": [
                {"priceType": "https://schema.org/ListPrice", "price": 90, "priceCurrency": "USD"},
                {"price": 60, "priceCurrency": "USD"},
            ],
        }
        self.assertEqual(self.read(json_ld(product(name="Hat", offers=offers))).price, "60.00")

    def test_open_graph(self) -> None:
        found = self.read(
            '<meta property="og:site_name" content="Little Shop">'
            '<meta property="og:title" content="Wool blanket | Little Shop">'
            '<meta property="og:image" content="//cdn.example/b.jpg?a=1&amp;b=2">'
            '<meta property="product:price:amount" content="85.00">'
            '<meta property="product:price:currency" content="usd">'
        )
        self.assertEqual((found.name, found.price), ("Wool blanket", "85.00"))
        self.assertEqual(found.images, ("https://cdn.example/b.jpg?a=1&b=2",))

    def test_microdata_price(self) -> None:
        found = self.read(
            '<meta property="og:title" content="Lamp">'
            '<meta itemprop="priceCurrency" content="USD"><span itemprop="price" content="32">'
        )
        self.assertEqual(found.price, "32.00")

    def test_another_currency_is_named_and_never_shown_as_dollars(self) -> None:
        found = self.read(json_ld(product(name="Mug", offers=offer("20", "EUR"))))
        self.assertEqual((found.price, found.other_currency), ("", "EUR"))

    def test_unclear_prices_are_left_out(self) -> None:
        for price in ("0", 0, "", None, True, "call us", "24,99", "1e9", "NaN", "-5", [], {}):
            with self.subTest(price=price):
                found = self.read(json_ld(product(name="Mug", offers=offer(price))))
                self.assertEqual((found.name, found.price), ("Mug", ""))
        no_currency = product(name="Mug", offers={"@type": "Offer", "price": "20"})
        self.assertEqual(self.read(json_ld(no_currency)).price, "")

    def test_a_page_with_no_product_gives_nothing(self) -> None:
        """A "prove you're human" page has a title too. It isn't a gift."""

        self.assertFalse(self.read("<title>Robot check</title>"))
        self.assertFalse(
            self.read(
                '<meta property="og:site_name" content="Shop">'
                '<meta property="og:title" content="Shop">'
            )
        )

    def test_related_products_are_not_the_gift(self) -> None:
        related = {
            "@type": "ItemList",
            "itemListElement": [{"item": product(name="Other", offers=offer("5"))}],
        }
        self.assertFalse(self.read(json_ld(related)))

    def test_broken_data_is_skipped(self) -> None:
        blocks = (
            '<script type="application/ld+json">{oops</script>'
            '<script type="application/ld+json">[[[null, 3, "x"]]]</script>'
        )
        found = self.read(blocks + json_ld(product(name="Kettle", image=[None, 4, {}], offers="x")))
        self.assertEqual(found.name, "Kettle")

    def test_long_names_fit_the_form(self) -> None:
        found = self.read(json_ld(product(name="word " * 100)))
        self.assertLessEqual(len(found.name), 200)
        self.assertTrue(found.name.endswith("word…"))

    def test_only_web_addresses_are_kept_for_photos(self) -> None:
        links = ["data:image/png;base64,AA", "javascript:alert(1)", "ftp://a/b", "file:///etc/passwd"]
        self.assertEqual(self.read(json_ld(product(name="K", image=links))).images, ())

    def test_prices_are_exact(self) -> None:
        self.assertEqual(link_lookup._priced(19.99, "USD"), [(Decimal("19.99"), "USD")])


class PublicAddressTests(TestCase):
    def test_private_and_special_addresses_are_refused(self) -> None:
        for address in (
            "127.0.0.1",
            "0.0.0.0",
            "10.0.0.5",
            "172.16.0.1",
            "192.168.1.1",
            "100.64.0.1",
            "169.254.169.254",
            "224.0.0.1",
            "255.255.255.255",
            "::1",
            "::",
            "fe80::1",
            "fe80::1%eth0",
            "fd12:3456::1",
            "ff02::1",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
            "64:ff9b::a9fe:a9fe",
            "2002:7f00:1::",
            "2001:0:a9fe:a9fe::1",
            "nonsense",
        ):
            with self.subTest(address=address):
                self.assertFalse(is_public(address))

    def test_ordinary_addresses_are_allowed(self) -> None:
        for address in ("93.184.215.14", "2606:4700::6810:84e5"):
            with self.subTest(address=address):
                self.assertTrue(is_public(address))


class ImageTypeTests(TestCase):
    def test_type_comes_from_the_bytes(self) -> None:
        self.assertEqual(image_type(JPEG), "image/jpeg")
        self.assertEqual(image_type(b"RIFF\0\0\0\0WEBPVP8 "), "image/webp")
        self.assertIsNone(image_type(b"<svg xmlns='http://www.w3.org/2000/svg'>"))
        self.assertIsNone(image_type(b"<html>"))
        self.assertIsNone(image_type(b""))


PUBLIC = "93.184.215.14"


def reply(
    body: bytes = b"", status: str = "200 OK", kind: str = "text/html; charset=utf-8", *headers: str
) -> bytes:
    head = [f"HTTP/1.1 {status}", f"Content-Type: {kind}", f"Content-Length: {len(body)}", *headers]
    return "\r\n".join(head).encode() + b"\r\n\r\n" + body


class FetchTests(TestCase):
    """The real request code against a small server on this machine.

    Names resolve to a public address, as they would for a shop, and the
    socket is then opened to the test server instead. TLS is Python's own.
    """

    def setUp(self) -> None:
        self.replies: list = []
        self.requests: list[bytes] = []
        self.dialled: list[tuple[str, str]] = []
        self.names = {"shop.example": [PUBLIC], "cdn.example": [PUBLIC]}
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        threading.Thread(target=self._serve, args=(server,), daemon=True).start()

        def open_socket(host, address, seconds):
            self.dialled.append((host, address))
            return socket.create_connection(server.getsockname(), timeout=seconds)

        for name, fake in (
            ("_open_socket", open_socket),
            ("_resolve", lambda host, seconds: self.names.get(host, [])),
        ):
            patch = mock.patch.object(link_lookup, name, fake)
            patch.start()
            self.addCleanup(patch.stop)

    def _serve(self, server: socket.socket) -> None:
        with contextlib.suppress(OSError):
            while True:
                peer, _ = server.accept()
                with peer, contextlib.suppress(OSError):
                    self.requests.append(peer.recv(65536))
                    answer = self.replies.pop(0)
                    if callable(answer):
                        answer(peer)
                    else:
                        peer.sendall(answer)

    def assert_fails(self, reason: str, url: str = PAGE) -> None:
        with self.assertRaises(LookupFailed) as caught:
            look_up(url)
        self.assertEqual(caught.exception.reason, reason)

    KETTLE = json_ld(product(name="Kettle", offers=offer("48"))).encode()

    def test_reads_a_page_and_says_who_is_asking(self) -> None:
        self.replies = [reply(self.KETTLE)]
        self.assertEqual(look_up(f"{PAGE}?color=dark blue").price, "48.00")
        request = self.requests[0].decode()
        self.assertIn("GET /products/kettle?color=dark%20blue HTTP/1.1\r\n", request)
        self.assertIn("Host: shop.example\r\n", request)
        self.assertIn(f"User-Agent: {link_lookup.USER_AGENT}\r\n", request)
        self.assertNotIn("Cookie", request)
        self.assertEqual(self.dialled, [("shop.example", PUBLIC)])

    def test_reads_a_zipped_page(self) -> None:
        self.replies = [reply(gzip.compress(self.KETTLE), "200 OK", "text/html", "Content-Encoding: gzip")]
        self.assertEqual(look_up(PAGE).name, "Kettle")

    def test_follows_redirects_and_checks_each_one(self) -> None:
        self.names["internal.example"] = ["10.0.0.5"]
        self.replies = [
            reply(b"", "301 Moved", "text/html", "Location: http://shop.example/p/2"),
            reply(self.KETTLE),
        ]
        self.assertEqual(look_up(PAGE).name, "Kettle")
        self.assertIn(b"GET /p/2 ", self.requests[1])
        for target in (
            "https://internal.example/",
            "https://127.0.0.1/",
            "https://shop.example:8443/",
            "https://user:pass@shop.example/",
            "ftp://shop.example/",
            "file:///etc/passwd",
        ):
            with self.subTest(target=target):
                self.dialled.clear()
                self.replies = [reply(b"", "302 Found", "text/html", f"Location: {target}")]
                self.assert_fails("unreadable")
                self.assertEqual(len(self.dialled), 1)

    def test_gives_up_on_endless_redirects(self) -> None:
        self.replies = [reply(b"", "302 Found", "text/html", f"Location: {PAGE}")] * 20
        self.assert_fails("unreadable")
        self.assertEqual(len(self.dialled), link_lookup.MAX_REDIRECTS + 1)

    def test_a_private_address_is_never_dialled(self) -> None:
        self.names["mixed.example"] = [PUBLIC, "10.0.0.5"]
        self.names["metadata.example"] = ["169.254.169.254"]
        for url in (
            "https://mixed.example/",
            "https://metadata.example/latest/meta-data/",
            "https://nowhere.example/",
            "http://shop.example/",
            "https://shop.example:22/",
            "https://[::1]/",
            "https:///x",
            "https://" + "a" * 3000 + ".example/",
        ):
            with self.subTest(url=url[:50]):
                self.assert_fails("unreadable", url)
        self.assertEqual(self.dialled, [])

    def test_a_refusal_is_final(self) -> None:
        for status in ("403 Forbidden", "429 Too Many Requests", "503 Service Unavailable"):
            with self.subTest(status=status):
                self.dialled.clear()
                self.replies = [reply(b"no", status)]
                self.assert_fails("refused")
                self.assertEqual(len(self.dialled), 1)

    def test_other_answers_are_unreadable(self) -> None:
        for answer in (
            reply(b"gone", "404 Not Found"),
            reply(b"%PDF", "200 OK", "application/pdf"),
            reply(b"<title>Robot check</title>"),
            reply(b"x", "200 OK", "text/html", "Content-Encoding: br"),
            reply(b"not gzip", "200 OK", "text/html", "Content-Encoding: gzip"),
            b"what\r\n\r\n",
            b"",
        ):
            with self.subTest(answer=answer[:60]):
                self.replies = [answer]
                self.assert_fails("unreadable")

    def test_big_pages_are_dropped(self) -> None:
        with mock.patch.object(link_lookup, "MAX_PAGE_BYTES", 10_000):
            for answer in (
                reply(self.KETTLE + b" " * 10_000),
                reply(gzip.compress(self.KETTLE + b" " * 5_000_000), "200 OK", "text/html", "Content-Encoding: gzip"),
            ):
                self.replies = [answer]
                self.assert_fails("unreadable")

    def test_a_slow_shop_is_cut_off(self) -> None:
        """Even one that keeps sending a byte at a time."""

        def drip(peer: socket.socket) -> None:
            peer.sendall(b"HTTP/1.1 200 OK\r\nX-Slow: ")
            for _ in range(200):
                peer.sendall(b"a")
                time.sleep(0.02)

        self.replies = [drip]
        started = time.monotonic()
        with mock.patch.object(link_lookup, "SECONDS", 0.3):
            self.assert_fails("slow")
        self.assertLess(time.monotonic() - started, 2)

    def test_photo_falls_through_to_the_next_link(self) -> None:
        self.replies = [
            reply(b"", "404 Not Found"),
            reply(b"<svg/>", "200 OK", "image/svg+xml"),
            reply(JPEG, "200 OK", "text/plain"),
        ]
        links = [f"https://cdn.example/{n}" for n in range(3)]
        self.assertEqual(fetch_photo(links), (JPEG, "image/jpeg"))
        with self.assertRaises(LookupFailed):
            fetch_photo([])


class ResolveTests(TestCase):
    def test_localhost_is_refused_by_the_real_lookup(self) -> None:
        with self.assertRaises(LookupFailed):
            look_up("https://localhost/")

    def test_a_stuck_name_lookup_does_not_hold_the_form(self) -> None:
        with (
            mock.patch.object(socket, "getaddrinfo", lambda *a, **k: time.sleep(1)),
            self.assertRaises(LookupFailed) as caught,
        ):
            link_lookup._resolve("shop.example", 0.05)
        self.assertEqual(caught.exception.reason, "slow")
