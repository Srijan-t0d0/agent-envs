"""The desktop's network rules: deny everything, except one forwarded app if given."""

import ipaddress

# Runs before desktop startup. Harbor's own deny-all remains installed as well.
# Priority precedes Harbor's TCP redirection; no DNS/ICMP/local-destination bypass.
FIREWALL = """table inet desktop_guard {
 chain output {
  type filter hook output priority -150; policy drop;
  ct direction reply tcp sport { 5900, 6080 } counter accept
  oifname "lo" ip daddr 127.0.0.1 tcp dport 5900 counter accept
  counter drop
 }
 chain input {
  type filter hook input priority -150; policy drop;
  tcp dport 6080 ct direction original counter accept
  iifname "lo" ip saddr 127.0.0.1 tcp dport 5900 counter accept
  iifname "lo" ip saddr 127.0.0.1 tcp sport 5900 ct direction reply counter accept
  counter drop
 }
 chain forward {
  type filter hook forward priority -150; policy drop;
 }
}
"""

# Set by the sidecar's one forwarder on its own packets. Setting a mark needs
# NET_ADMIN, which no desktop process has. Harbor's rules exempt the same mark.
FORWARD_MARK = 114514

HOST_ALIAS = "host.docker.internal"


def firewall_rules(app: tuple[str, int] | None = None) -> str:
    """The guard table, plus one loopback port forwarded to one host app."""
    if app is None:
        return FIREWALL
    address, port = str(ipaddress.IPv4Address(app[0])), int(app[1])
    if not 1024 <= port <= 65535 or port in (5900, 6080, 12345):
        raise ValueError("unsupported app port")
    outgoing = f"""  ct direction reply oifname "lo" tcp sport {port} counter accept
  oifname "lo" ip daddr 127.0.0.1 tcp dport {port} counter accept
  meta mark {FORWARD_MARK} ip daddr {address} tcp dport {port} counter accept
  counter drop
 }}
 chain input {{"""
    incoming = f"""  iifname "lo" ip saddr 127.0.0.1 tcp dport {port} counter accept
  iifname "lo" ip saddr 127.0.0.1 tcp sport {port} ct direction reply counter accept
  ip saddr {address} tcp sport {port} ct direction reply counter accept
  counter drop
 }}
 chain forward {{"""
    return FIREWALL.replace("  counter drop\n }\n chain input {", outgoing).replace(
        "  counter drop\n }\n chain forward {", incoming
    )


# Pin reviewed content/config, not just an operator-supplied immutable identifier.
FIREWALL_FINGERPRINT = (
    "5611baba8ef4a5ffa3982625b430b1be31f7a3f880d479497d912ea7d81cf5d6"
)
