# Bequeme Targets für die Orange-Pi-KI. Vom Mac im Verzeichnis orange-pi-ai/ ausführen.
ANSIBLE_DIR := ansible
PLAYBOOK    := $(ANSIBLE_DIR)/site.yml
MAINT       := $(ANSIBLE_DIR)/maintenance.yml
AOPTS       := -i $(ANSIBLE_DIR)/inventory.ini

.PHONY: help discover deploy check update pull-models maintenance-open maintenance-lock logs

help:
	@echo "discover           - Orange Pi im Netz finden"
	@echo "deploy             - vollständige Bereitstellung (Härtung+Docker+KI-Stack+Monitoring)"
	@echo "check              - Trockenlauf (--check) des Hauptplaybooks"
	@echo "maintenance-open   - Egress temporär öffnen (Wartung)"
	@echo "update             - OS-Sicherheitsupdates (nur mit offenem Egress)"
	@echo "pull-models        - Ollama-Modelle ziehen (nur mit offenem Egress)"
	@echo "maintenance-lock   - Egress wieder schließen (Normalzustand)"

discover:
	./scripts/discover-orangepi.sh

deploy:
	cd $(ANSIBLE_DIR) && ansible-playbook site.yml

check:
	cd $(ANSIBLE_DIR) && ansible-playbook site.yml --check --diff

maintenance-open:
	cd $(ANSIBLE_DIR) && ansible-playbook maintenance.yml -e egress_maintenance=true --tags egress
	@echo ">> Egress offen. UniFi-VLAN-WAN-Regel ggf. temporär deaktivieren. Danach: make maintenance-lock"

update:
	cd $(ANSIBLE_DIR) && ansible-playbook maintenance.yml --tags os-update

pull-models:
	cd $(ANSIBLE_DIR) && ansible-playbook maintenance.yml --tags models

maintenance-lock:
	cd $(ANSIBLE_DIR) && ansible-playbook maintenance.yml -e egress_maintenance=false --tags egress
	@echo ">> Egress gesperrt (Normalzustand)."

logs:
	cd $(ANSIBLE_DIR) && ansible orangepi -m command -a "docker compose -f /opt/orange-pi-ai/stack/docker-compose.yml logs --tail=50"
