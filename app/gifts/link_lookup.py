"""Read a gift's name, price and photo from its link.

The server opens an address somebody typed, so this file is mostly limits:

* https on port 443 only, for the link and for every redirect.
* The host name is looked up once. Every address it gives must be public, and
  the connection goes to that same address, so a second lookup can't swap in
  a private one.
* One deadline covers the name lookup, the connection, redirects and reading.
  Sizes are capped before and after unzipping.
* It says who it is and takes no for an answer. A shop that refuses is not
  asked again in another way.

Nothing here knows about lists, items or people, so a lookup can't tell
anyone that a gift is claimed.

Standard library only. To see what it finds for some links, from ``app/``:

    python3 -m gifts.link_lookup https://shop.example/gift
"""

import http.client
import ipaddress
import json
import re
import socket
import ssl
import sys
import threading
import time
import zlib
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qs, quote, urljoin, urlsplit

USER_AGENT = "GiftedLinkPreview/1.0 (+https://getgiftedapp.com)"

SECONDS = 6
MAX_REDIRECTS = 4
MAX_PAGE_BYTES = 3_000_000
MAX_IMAGE_BYTES = 8_000_000
MAX_LINK_LENGTH = 2000
MAX_IMAGE_LINKS = 3

NAME_LENGTH = 200

_REDIRECTS = {301, 302, 303, 307, 308}
_REFUSED = {401, 403, 405, 406, 429, 451, 503}
_PUBLIC_IPV6 = ipaddress.ip_network("2000::/3")
# Inside 2000::/3, but each can carry a private IPv4 address.
_IPV6_WRAPPERS = (
    ipaddress.ip_network("2001::/23"),
    ipaddress.ip_network("2002::/16"),
)
_TLS = ssl.create_default_context()


class LookupFailed(Exception):
    """``reason`` is ``"refused"``, ``"slow"`` or ``"unreadable"``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class Found:
    """What a page says about its product. Anything missing is ``""``."""

    name: str = ""
    price: str = ""
    # Set when the only price is in another currency, e.g. ``"EUR"``.
    other_currency: str = ""
    images: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.name or self.price or self.images)


@dataclass(frozen=True, slots=True)
class _Reply:
    url: str
    content_type: str
    charset: str
    body: bytes


def look_up(url: str) -> Found:
    """The product on this page. Raises ``LookupFailed`` when there isn't one."""

    deadline = time.monotonic() + SECONDS
    reply = _fetch(url, "text/html,application/xhtml+xml", MAX_PAGE_BYTES, deadline)
    if reply.content_type not in {"text/html", "application/xhtml+xml"}:
        raise LookupFailed("unreadable")
    try:
        found = read_page(_decode(reply), reply.url, asked_url=url)
    except (AssertionError, RecursionError, ValueError):
        # Markup too broken for the parser, or nested too deeply.
        raise LookupFailed("unreadable") from None
    if not found:
        raise LookupFailed("unreadable")
    return found


def fetch_photo(urls: Iterable[str]) -> tuple[bytes, str]:
    """The first of these that is an image, as ``(bytes, type)``.

    One deadline covers them all. The type comes from the bytes, not the shop.
    """

    deadline = time.monotonic() + SECONDS
    failure = LookupFailed("unreadable")
    for url in urls:
        try:
            body = _fetch(url, "image/jpeg,image/png,image/webp", MAX_IMAGE_BYTES, deadline).body
        except LookupFailed as problem:
            failure = problem
            continue
        if kind := image_type(body):
            return body, kind
    raise failure


def image_type(body: bytes) -> str | None:
    """Photo formats a browser can draw. SVG is left out: it can hold scripts."""

    if body.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if body.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if body.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    if body[4:12] in {b"ftypavif", b"ftypavis"}:
        return "image/avif"
    return None


# --- Fetching ---------------------------------------------------------------


def is_public(address: str) -> bool:
    """True for an ordinary internet address.

    Refuses private, loopback, link-local (cloud metadata), carrier and
    reserved ranges, and IPv6 forms that carry an IPv4 address inside.
    """

    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and (
        ip not in _PUBLIC_IPV6 or any(ip in wrapper for wrapper in _IPV6_WRAPPERS)
    ):
        return False
    return ip.is_global and not ip.is_multicast


def _resolve(host: str, seconds: float) -> list[str]:
    """Addresses for ``host``. The system call has no timeout, so it gets one."""

    answer: list[str] = []

    def ask() -> None:
        try:
            rows = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            return
        # IPv4 first: not every server has a way out over IPv6.
        rows.sort(key=lambda row: row[0] != socket.AF_INET)
        answer.extend(dict.fromkeys(row[4][0] for row in rows))

    thread = threading.Thread(target=ask, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise LookupFailed("slow")
    return answer


def _open_socket(host: str, address: str, seconds: float) -> socket.socket:
    """A connection to ``address``, with TLS checked against ``host``.

    The handshake is left to the caller, which has the deadline.
    """

    raw = socket.create_connection((address, 443), timeout=seconds)
    try:
        return _TLS.wrap_socket(
            raw, server_hostname=host, do_handshake_on_connect=False
        )
    except BaseException:
        raw.close()
        raise


def _split(url: str) -> tuple[str, str]:
    """``(host, path and query)`` of an address this file may open."""

    if len(url) > MAX_LINK_LENGTH:
        raise LookupFailed("unreadable")
    try:
        parts = urlsplit(url)
        port = parts.port
        host = (parts.hostname or "").encode("idna").decode("ascii")
    except (ValueError, UnicodeError):
        raise LookupFailed("unreadable") from None
    if (
        parts.scheme != "https"
        or not re.fullmatch(r"[a-z0-9_.-]+", host)
        or port not in {None, 443}
        or parts.username is not None
        or parts.password is not None
    ):
        raise LookupFailed("unreadable")
    # Quote spaces and accents, and keep what is already quoted.
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
    if parts.query:
        path += "?" + quote(parts.query, safe="/%:@!$&'()*+,;=~-._?[]")
    return host, path


def _fetch(url: str, accept: str, max_bytes: int, deadline: float) -> _Reply:
    for _hop in range(MAX_REDIRECTS + 1):
        host, path = _split(url)
        addresses = _resolve(host, _left(deadline))
        if not addresses or not all(is_public(address) for address in addresses):
            raise LookupFailed("unreadable")
        reply = _get(host, path, addresses[0], url, accept, max_bytes, deadline)
        if isinstance(reply, _Reply):
            return reply
        url = re.sub(r"^http://", "https://", urljoin(url, reply))
    raise LookupFailed("unreadable")


def _left(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise LookupFailed("slow")
    return left


def _get(
    host: str,
    path: str,
    address: str,
    url: str,
    accept: str,
    max_bytes: int,
    deadline: float,
) -> _Reply | str:
    """One request. Returns the reply, or where it redirects to."""

    connection = http.client.HTTPConnection(host)
    stop: threading.Timer | None = None
    try:
        sock = _open_socket(host, address, _left(deadline))
        connection.sock = sock
        # A timeout on each read doesn't stop a server that sends one byte at
        # a time, so the connection is cut at the deadline whatever happens.
        # The plain socket method: the TLS one isn't safe from another thread.
        stop = threading.Timer(_left(deadline), _cut, [sock])
        stop.daemon = True
        stop.start()
        if isinstance(sock, ssl.SSLSocket):
            sock.do_handshake()
        connection.putrequest("GET", path, skip_accept_encoding=True)
        connection.putheader("User-Agent", USER_AGENT)
        connection.putheader("Accept", accept)
        connection.putheader("Accept-Language", "en-US,en;q=0.8")
        connection.putheader("Accept-Encoding", "gzip")
        connection.putheader("Connection", "close")
        connection.endheaders()
        response = connection.getresponse()
        if response.status in _REDIRECTS:
            target = response.getheader("Location")
            if not target:
                raise LookupFailed("unreadable")
            return target
        if response.status in _REFUSED:
            raise LookupFailed("refused")
        if response.status != 200:
            raise LookupFailed("unreadable")
        return _Reply(
            url=url,
            content_type=response.headers.get_content_type(),
            charset=response.headers.get_content_charset() or "",
            body=_read(response, max_bytes, deadline),
        )
    except LookupFailed:
        raise
    except (OSError, http.client.HTTPException, ValueError, zlib.error):
        slow = time.monotonic() >= deadline - 0.05
        raise LookupFailed("slow" if slow else "unreadable") from None
    finally:
        if stop is not None:
            stop.cancel()
        connection.close()


def _cut(sock: socket.socket) -> None:
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        pass


def _read(
    response: http.client.HTTPResponse, max_bytes: int, deadline: float
) -> bytes:
    encoding = (response.getheader("Content-Encoding") or "identity").strip().lower()
    if encoding not in {"identity", "gzip", "x-gzip"}:
        raise LookupFailed("unreadable")
    unzip = None if encoding == "identity" else zlib.decompressobj(31)
    body = bytearray()
    while chunk := response.read1(65536):
        _left(deadline)
        body += unzip.decompress(chunk, max_bytes + 1 - len(body)) if unzip else chunk
        if len(body) > max_bytes:
            raise LookupFailed("unreadable")
    _left(deadline)
    return bytes(body)


def _decode(reply: _Reply) -> str:
    charset = reply.charset
    if not charset:
        match = re.search(rb"<meta[^>]{0,200}charset=[\"']?([\w-]+)", reply.body[:4096])
        charset = match.group(1).decode("ascii") if match else "utf-8"
    try:
        return reply.body.decode(charset, "replace")
    except LookupError:
        return reply.body.decode("utf-8", "replace")


# --- Reading the page -------------------------------------------------------


class _PageParser(HTMLParser):
    """Collects ``<meta>`` values, ``itemprop`` values and JSON-LD blocks."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.props: dict[str, str] = {}
        self.blocks: list[str] = []
        self._block: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        values = {key: value or "" for key, value in attrs}
        if tag == "script":
            if values.get("type", "").split(";")[0].strip().lower() == "application/ld+json":
                self._block = []
            return
        content = values.get("content", "").strip()
        if not content:
            return
        if tag == "meta":
            key = (values.get("property") or values.get("name") or "").strip().lower()
            if key:
                self.meta.setdefault(key, content)
        if prop := values.get("itemprop"):
            self.props.setdefault(prop.strip(), content)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag == "script":
            self._block = None

    def handle_data(self, data):
        if self._block is not None:
            self._block.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._block is not None:
            self.blocks.append("".join(self._block))
            self._block = None


def read_page(html: str, page_url: str, *, asked_url: str = "") -> Found:
    """Product data that shops publish for search engines and link previews.

    JSON-LD first, then Open Graph, then microdata. The page's ``<title>`` is
    not used: on a "prove you're human" page it isn't the gift's name.
    """

    parser = _PageParser()
    parser.feed(html)
    parser.close()
    meta = parser.meta
    product = _find_product(parser.blocks)

    name = _text(product.get("name")) or _open_graph_name(meta)
    variant = _variant(asked_url) or _variant(page_url)
    prices = _offer_prices(product, variant)
    if not prices:
        for amount, currency in (
            (meta.get("product:sale_price:amount"), meta.get("product:sale_price:currency")),
            (meta.get("product:price:amount"), meta.get("product:price:currency")),
            (meta.get("og:price:amount"), meta.get("og:price:currency")),
            (parser.props.get("price"), parser.props.get("priceCurrency")),
        ):
            prices = _priced(amount, currency)
            if prices:
                break
    price, other_currency = _format_prices(prices)

    images = _image_links(product.get("image"))
    images += [
        meta.get(key, "")
        for key in ("og:image:secure_url", "og:image", "og:image:url", "twitter:image")
    ]
    return Found(
        name=_shorten(name),
        price=price,
        other_currency=other_currency,
        images=_clean_images(images, page_url),
    )


def _open_graph_name(meta: dict[str, str]) -> str:
    name = _text(meta.get("og:title") or meta.get("twitter:title"))
    site = _text(meta.get("og:site_name"))
    if site:
        if name.casefold() == site.casefold():
            return ""
        name = re.sub(rf"\s*[|:·–—-]\s*{re.escape(site)}$", "", name, flags=re.IGNORECASE)
    return name


def _find_product(blocks: list[str]) -> dict:
    """The page's own product. Lists of related products are not searched."""

    for block in blocks:
        try:
            data = json.loads(block, strict=False)
        except (ValueError, RecursionError):
            continue
        waiting = [data]
        for _step in range(500):
            if not waiting:
                break
            node = waiting.pop(0)
            if isinstance(node, list):
                waiting.extend(node[:100])
            elif isinstance(node, dict):
                if _is_type(node, "Product", "ProductGroup", "IndividualProduct"):
                    return node
                waiting.extend(
                    node[key]
                    for key in ("@graph", "mainEntity", "mainEntityOfPage")
                    if key in node
                )
    return {}


def _is_type(node: dict, *names: str) -> bool:
    kinds = node.get("@type")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    return any(
        isinstance(kind, str) and re.split(r"[/#:]", kind)[-1] in names
        for kind in kinds
    )


def _dicts(value: object) -> list[dict]:
    """A dict, or a list of them, as a list. Sites use either."""

    rows = value if isinstance(value, list) else [value]
    return [row for row in rows[:300] if isinstance(row, dict)]


def _variant(url: str) -> str:
    """The size or color a link points at, as Shopify shops write it."""

    try:
        return parse_qs(urlsplit(url).query).get("variant", [""])[0]
    except ValueError:
        return ""


def _offer_prices(product: dict, variant: str) -> list[tuple[Decimal, str]]:
    offers = _dicts(product.get("offers"))
    for version in _dicts(product.get("hasVariant")):
        offers += [
            {"url": version.get("url"), **offer}
            for offer in _dicts(version.get("offers"))
        ]
    if variant:
        chosen = [o for o in offers if _variant(_text(o.get("url"))) == variant]
        offers = chosen or offers
    prices: list[tuple[Decimal, str]] = []
    for offer in offers:
        prices += _one_offer(offer)
    return prices


def _one_offer(offer: dict) -> list[tuple[Decimal, str]]:
    currency = offer.get("priceCurrency")
    if low := _priced(offer.get("lowPrice"), currency):
        return low + _priced(offer.get("highPrice"), currency)
    if price := _priced(offer.get("price"), currency):
        return price
    for spec in _dicts(offer.get("priceSpecification")):
        # The crossed-out "was" price is listed the same way, with a type.
        if re.search(r"ListPrice|Strikethrough|SRP|MSRP", _text(spec.get("priceType"))):
            continue
        if price := _priced(spec.get("price"), spec.get("priceCurrency") or currency):
            return price
    nested = _dicts(offer.get("offers"))
    return [price for inner in nested for price in _one_offer({"priceCurrency": currency, **inner})]


def _priced(amount: object, currency: object) -> list[tuple[Decimal, str]]:
    """``[(amount, currency)]``, or ``[]`` when either is missing or unclear."""

    if isinstance(amount, bool) or not isinstance(amount, (str, int, float)):
        return []
    code = _text(currency).upper()
    text = str(amount).strip().removeprefix("$").strip()
    if not re.fullmatch(r"[A-Z]{3}", code) or not re.fullmatch(
        r"(\d{1,3}(,\d{3})+|\d{1,9})(\.\d{1,6})?", text
    ):
        return []
    try:
        value = Decimal(text.replace(",", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        return []
    # Shops write 0 for "not sold right now".
    return [(value, code)] if value > 0 else []


def _format_prices(prices: list[tuple[Decimal, str]]) -> tuple[str, str]:
    """``(price text, other currency)``. The app's prices are US dollars."""

    dollars = [amount for amount, currency in prices if currency == "USD"]
    if not dollars:
        return "", prices[0][1] if prices else ""
    low = min(dollars)
    return (f"{low}" if low == max(dollars) else f"from {low}"), ""


def _image_links(value: object) -> list[str]:
    rows = value if isinstance(value, list) else [value]
    links = []
    for row in rows[:10]:
        if isinstance(row, dict):
            row = row.get("contentUrl") or row.get("url")
        if isinstance(row, str):
            links.append(row)
    return links


def _clean_images(links: list[str], page_url: str) -> tuple[str, ...]:
    cleaned: list[str] = []
    for link in links:
        if not link.strip():
            continue
        try:
            link = urljoin(page_url, unescape(link.strip()))
        except ValueError:
            continue
        link = re.sub(r"^http://", "https://", link)
        if link.startswith("https://") and len(link) <= MAX_LINK_LENGTH and link not in cleaned:
            cleaned.append(link)
    return tuple(cleaned[:MAX_IMAGE_LINKS])


def _text(value: object) -> str:
    """One line of plain text. JSON-LD often holds HTML entities."""

    if not isinstance(value, str):
        return ""
    return " ".join(unescape(value).split())


def _shorten(name: str) -> str:
    if len(name) <= NAME_LENGTH:
        return name
    return name[: NAME_LENGTH - 1].rsplit(" ", 1)[0] + "…"


def main(links: list[str]) -> None:
    for link in links:
        print(link)
        try:
            found = look_up(link)
        except LookupFailed as failure:
            print(f"  nothing: {failure.reason}")
            continue
        price = found.price or "-"
        if found.other_currency:
            price = f"- (listed in {found.other_currency})"
        try:
            body, kind = fetch_photo(found.images)
            photo = f"{kind}, {len(body) // 1000} KB"
        except LookupFailed as failure:
            photo = f"failed: {failure.reason}" if found.images else "-"
        print(f"  name:  {found.name or '-'}\n  price: {price}\n  photo: {photo}")


if __name__ == "__main__":
    main(sys.argv[1:])
