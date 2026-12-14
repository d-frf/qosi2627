from core.services.base import CoreService, ServiceMode

class VoipService(CoreService):
    name: str = "VoipService"
    group: str = "VNF"
    files: list[str] = ["start_voip_server.sh"]
    executables: list[str] = ["bash"]
    startup: list[str] = ["bash start_voip_server.sh"]
    # shutdown: list[str] = [""]
    validation_mode: ServiceMode = ServiceMode.NON_BLOCKING

    def get_text_template(self, name:str) -> str:
        return """
#!/usr/bin/bash

set -euo pipefail
cd /volume/qosi2627/src/monitor/
./start_voip.sh > service_voip.log 2>&1
        """