from core.services.base import CoreService, ServiceMode


class MonitorService(CoreService):
    name: str = "MonitorService"
    group: str = "VNF"
    files: list[str] = ["start_monitor.sh"]
    executables: list[str] = ["/opt/core/venv/bin/python3", "bash", "iptables"]
    startup: list[str] = ["bash start_monitor.sh"]
    shutdown: list[str] = [
        "bash -c 'cd /volume/qosi2627/src/monitor && ./monitor.sh exportador stop || true'"
    ]
    validation_mode: ServiceMode = ServiceMode.NON_BLOCKING

    def get_text_template(self, name: str) -> str:
        return """
#!/usr/bin/bash

set -euo pipefail

start_dir=/volume/qosi2627/src/monitor
start_file="$start_dir/monitor.sh"
[ -f "$start_file" ]

cd "$start_dir"
bash "$start_file" exportador start > service_monitor.log 2>&1
"""