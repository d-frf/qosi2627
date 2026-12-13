from core.config import ConfigString, Configuration
from core.services.base import CoreService, ServiceMode

class ClassifierService(CoreService):
    name: str = "ClassifierService"
    group: str = "VNF"
    files: list[str] = ["start_classifier.sh"]
    executables: list[str] = ["/opt/core/venv/bin/python3","bash","iptables"]
    startup: list[str] = ["bash start_classifier.sh"]
    shutdown: list[str] = ["pkill python3 || true"]
    validation_mode: ServiceMode = ServiceMode.NON_BLOCKING

    def get_text_template(self, name:str) -> str:
        return """
#!/usr/bin/bash

set -euo pipefail

cd /volume/qosi2627/src/
./nfqueue_activate.sh
python3 -m classifier.app
"""