#!/usr/bin/env bash
# Revue du trafic réseau de la plateforme (ENF-01 : traitement local, aucune donnée vers un tiers).
#
#   ./scripts/demo/revue_reseau.sh demarrer   # avant de lancer le scénario : commence l'écoute
#   ./scripts/demo/revue_reseau.sh arreter    # après le scénario : arrête et résume
#
# L'écoute se fait dans l'espace réseau du conteneur api (conteneur auxiliaire netshoot,
# rien n'est installé sur la machine). Tout ce que l'API envoie ou reçoit est enregistré
# dans revue_reseau/api.pcap (ouvrable dans Wireshark), puis résumé :
#   - noms de domaine demandés (DNS) ;
#   - adresses contactées hors du réseau Docker et de la machine hôte.
# Attendu : au premier démarrage, huggingface.co (téléchargement des modèles, une fois) ;
# ensuite, uniquement host.docker.internal:11434 (Ollama sur la machine). Aucun autre hôte.
set -euo pipefail
API=testguardai_api
DOSSIER="$(pwd)/revue_reseau"
IMAGE=nicolaka/netshoot

case "${1:-}" in
  demarrer)
    mkdir -p "$DOSSIER"
    docker rm -f tg_ecoute >/dev/null 2>&1 || true
    docker run -d --name tg_ecoute --net "container:$API" -v "$DOSSIER:/out" "$IMAGE" \
      tcpdump -i any -nn -U -w /out/api.pcap >/dev/null
    echo "Écoute lancée sur $API → $DOSSIER/api.pcap. Dérouler le scénario, puis : $0 arreter"
    ;;
  arreter)
    docker stop tg_ecoute >/dev/null && docker rm tg_ecoute >/dev/null
    echo "== Noms de domaine demandés"
    docker run --rm -v "$DOSSIER:/out" "$IMAGE" \
      tshark -r /out/api.pcap -Y "dns.flags.response == 0" -T fields -e dns.qry.name 2>/dev/null \
      | sort | uniq -c | sort -rn | tee "$DOSSIER/dns.txt"
    echo "== Connexions sortantes (adresse:port, nombre de paquets)"
    docker run --rm -v "$DOSSIER:/out" "$IMAGE" \
      tshark -r /out/api.pcap -Y "tcp.flags.syn == 1 && tcp.flags.ack == 0" \
      -T fields -e ip.dst -e tcp.dstport 2>/dev/null \
      | sort | uniq -c | sort -rn | tee "$DOSSIER/connexions.txt"
    echo
    echo "Résumé enregistré dans $DOSSIER (dns.txt, connexions.txt, api.pcap)."
    echo "À vérifier : aucune autre destination que Hugging Face (1er démarrage) et l'hôte (Ollama)."
    ;;
  *)
    echo "usage : $0 demarrer|arreter" >&2; exit 2 ;;
esac
