"""Scam check, adapted from the AES fork: fixed signs, read offline.

The suspicious link is never visited and nothing is looked up online, so
checking a message cannot tip off the sender or hand them anything. The
verdict comes from these fixed checks, never from a model's guess.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

SHORTENERS = {'bit.ly', 'tinyurl.com', 't.co', 'goo.gl', 'ow.ly', 'is.gd', 'buff.ly', 'rebrand.ly',
              'cutt.ly', 'rb.gy', 't.ly', 'tiny.cc', 's.id', 'v.gd', 'qrco.de'}
ODD_ENDINGS = {'zip', 'mov', 'top', 'xyz', 'click', 'country', 'gq', 'tk', 'ml', 'cf', 'ga', 'work',
               'rest', 'cam', 'icu', 'monster', 'quest', 'sbs', 'cfd', 'buzz', 'lol', 'mom', 'beauty', 'hair'}
BRANDS = {
    'paypal': ('paypal.com',), 'apple': ('apple.com', 'icloud.com'), 'amazon': ('amazon.com', 'amazon.co.uk'),
    'microsoft': ('microsoft.com', 'live.com', 'outlook.com'), 'google': ('google.com', 'gmail.com'),
    'netflix': ('netflix.com',), 'chase': ('chase.com',), 'irs': ('irs.gov',), 'usps': ('usps.com',),
    'fedex': ('fedex.com',), 'ups': ('ups.com',), 'coinbase': ('coinbase.com',),
    'facebook': ('facebook.com',), 'instagram': ('instagram.com',), 'venmo': ('venmo.com',),
    'cashapp': ('cash.app',), 'zelle': ('zellepay.com',), 'steam': ('steampowered.com',),
    'ebay': ('ebay.com',), 'walmart': ('walmart.com',), 'linkedin': ('linkedin.com',),
}
WORDS = {
    'pushes you to act fast': ('urgent', 'immediately', 'within 24 hours', 'act now', 'final notice',
                               'last chance', 'account suspended', 'account locked', 'unusual activity'),
    'asks for money in a way that is hard to get back': ('gift card', 'bitcoin', 'crypto', 'wire transfer',
                                                         'western union', 'moneygram', 'prepaid card'),
    'asks for a password, code or account details': ('password', 'one-time code', 'verification code',
                                                     'security code', 'social security', 'card number'),
    'promises a prize': ('you have won', 'lottery', 'claim your prize', 'free gift', 'inheritance'),
    'threatens you': ('arrest warrant', 'legal action', 'court summons', 'deport'),
}
LINK = re.compile(r'https?://[^\s<>"\')]+|www\.[^\s<>"\')]+', re.I)


def _host(link: str) -> str:
    return (urlsplit(link if '://' in link else 'https://' + link).hostname or '').lower()


def check(text: str) -> dict[str, Any]:
    """Read a link or a whole message for the usual signs. Visits nothing."""
    text = str(text or '')
    low = text.lower()
    signs: list[str] = []
    for says, words in WORDS.items():
        if any(word in low for word in words):
            signs.append('It ' + says + '.')
    for link in LINK.findall(text):
        host = _host(link)
        if not host:
            continue
        if host in SHORTENERS:
            signs.append('The link is shortened (' + host + '), so where it really goes is hidden.')
        if host.rsplit('.', 1)[-1] in ODD_ENDINGS:
            signs.append('The link ends in .' + host.rsplit('.', 1)[-1] + ', an ending scams use a lot.')
        if re.search(r'\d+\.\d+\.\d+\.\d+', host):
            signs.append('The link is a bare number address, not a name.')
        if 'xn--' in host:
            signs.append('The link name is punycode, which can dress up as a familiar name.')
        for brand, real in BRANDS.items():
            if brand in host.replace('-', '') and not any(host == d or host.endswith('.' + d) for d in real):
                signs.append('The link dresses up as ' + brand + ' but is not ' + ' or '.join(real) + '.')
            elif brand in low and host and not any(host == d or host.endswith('.' + d) for d in real) \
                    and brand not in host:
                signs.append('It talks about ' + brand + ' but the link goes to ' + host + '.')
                break
    signs = list(dict.fromkeys(signs))
    verdict = ('Looks like a scam. Do not click, reply, or pay. Reach the company through its own app or the number on your card.'
               if len(signs) >= 2 else
               'One warning sign. Slow down and check through the company itself, not through this message.'
               if signs else
               'No usual scam signs found. That is not a guarantee: when money or codes are asked for, check through the company itself.')
    return {'signs': signs, 'verdict': verdict, 'visited': 'Nothing was visited or looked up online.'}
