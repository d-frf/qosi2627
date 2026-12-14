from core.services.base import CoreService, ServiceMode


class FirewallService(CoreService):
    name: str = "FirewallService"
    group: str = "VNF"
    files: list[str] = ["start_firewall.sh"]
    executables: list[str] = ["/opt/core/venv/bin/python3", "bash", "iptables"]
    startup: list[str] = ["bash start_firewall.sh"]
    shutdown: list[str] = ["pkill -f 'firewall\\.app' || true"]
    validation_mode: ServiceMode = ServiceMode.NON_BLOCKING

    def get_text_template(self, name: str) -> str:
        return """
#!/usr/bin/bash

set -euo pipefail

cd /volume/qosi2627/src/
./nfqueue_activate.sh tcp udp icmp
python3 -m firewall.app > service_firewall.log 2>&1
"""