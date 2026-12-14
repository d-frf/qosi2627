from core.services.base import CoreService, ServiceMode

class PolicerService(CoreService):
    name: str = "PolicerService"
    group: str = "VNF"
    files: list[str] = ["start_policer.sh"]
    executables: list[str] = ["/opt/core/venv/bin/python3","bash","iptables"]
    startup: list[str] = ["bash start_policer.sh"]
    shutdown: list[str] = ["pkill python3 || true"]
    validation_mode: ServiceMode = ServiceMode.NON_BLOCKING

    def get_text_template(self, name:str) -> str:
        return """
#!/usr/bin/bash

set -euo pipefail

cd /volume/qosi2627/src/policer
python3 policer.py > service_policer.log 2>&1
"""