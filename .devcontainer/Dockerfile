# La caja del agente: Python 3.13 (el de la imagen de producción) + node (el arnés) + Claude Code.
# Corre como usuario sin privilegios; sólo el firewall se levanta como root (sudo acotado).
FROM python:3.13-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      git curl jq dnsutils iptables ipset sudo ca-certificates nodejs npm \
    && rm -rf /var/lib/apt/lists/*

RUN npm install -g @anthropic-ai/claude-code

ARG USUARIO=agente
RUN useradd -m -s /bin/bash "$USUARIO" \
    && echo "$USUARIO ALL=(root) NOPASSWD: /usr/local/bin/init-firewall.sh" > /etc/sudoers.d/firewall \
    && chmod 0440 /etc/sudoers.d/firewall

COPY init-firewall.sh /usr/local/bin/init-firewall.sh
COPY allowlist.txt /usr/local/bin/allowlist.txt
RUN chmod 0755 /usr/local/bin/init-firewall.sh

USER $USUARIO
WORKDIR /workspace
