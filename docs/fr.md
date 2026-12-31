# LogonDigest · Guide français

[Accueil](../README.md) · [Exemple JSON](../examples/audit.json) · [Limites](evidence.md) · [Sécurité](../SECURITY.md)

Le collecteur de LogonDigest lit via LDAPS les listes de contrôle d’accès (ACL) des objets Active Directory et les chemins configurés. Il utilise SMB pour vérifier les permissions sur les scripts d’ouverture de session, les répertoires personnels, les dossiers de profil et les scripts de démarrage définis par stratégie de groupe.

La commande `report` lit un [audit JSON LogonDigest](../examples/audit.json). La commande `compare` en lit deux pour comparer les constats hors ligne. Les [données sources](../README.md#data-sources) décrivent la configuration et les permissions observées. Elles ne permettent pas de savoir qui s’est connecté ni si un script a été exécuté.

## Essayer la démo

Télécharge [la démo en français](../examples/report-fr.html) et ouvre le fichier dans ton navigateur. Tout fonctionne hors ligne. Pour voir les trois contrôles qui restent sans conclusion, sélectionne **Chemins** puis **Indéterminé**. Déplie la ligne **Profil du studio** pour lire la vérification conseillée.

Depuis le dépôt, avec Python 3.10 à 3.14 et pipx, lance les commandes suivantes.

```sh
pipx install .
logondigest demo --lang fr --html report-fr.html --json audit-demo.json --after-json audit-apres.json
```

Le rapport propose trois vues hors ligne.

- **Synthèse de direction** affiche la couverture, les tendances entre deux audits et les échéances du registre. Les filtres ne changent pas les totaux.
- **Revue technique** s’ouvre par défaut. Chaque ligne explique le constat et la vérification à effectuer. Sur un rapport d’une seule page, l’impression de cette vue inclut même les observations filtrées.
- **Suivi des corrections** affiche le responsable, le statut, la justification, l’historique et la prochaine revue. Les décisions se modifient avec `track`. Pour démarrer sur un seul audit, utilise `logondigest report audit-demo.json --save-tracking initial.json`, puis joins le registre au rapport avec `--tracking initial.json`.

**Garde le fichier HTML privé.** Il contient les anciennes justifications même quand la synthèse est affichée. Pour communiquer les chiffres, imprime la synthèse et vérifie le document obtenu avant de le transmettre.

Pour relire un rapport, utilise `logondigest report audit-demo.json --lang fr --html report-relecture.html`. Les noms des ressources importées restent ceux du JSON. Choisis un nouveau nom à chaque export. Les fichiers existants restent intacts.

Au-delà de **10 000 observations**, le fichier HTML devient une synthèse. Choisis un motif pour consulter les pages de détail de 250 observations maximum. Le fichier `.html.zip` contient la synthèse, le dossier `.pages` et l’index. Il est **non chiffré**. Extrais toute l’archive dans un dossier privé. Chaque export a sa propre référence pour éviter de mélanger deux audits. L’impression se limite à la page ouverte.

**Rechercher dans tout le rapport** permet de retrouver une ressource par nom ou identifiant et d’ouvrir directement la ligne correspondante. **Aller à la page** donne accès à un numéro dans le groupe sélectionné. Sans JavaScript, utilise **Toutes les pages** et sélectionne l’identifiant à la main. Le script intégré fonctionne sans réseau.

## Comparer deux audits

```sh
logondigest compare audit-demo.json audit-apres.json --lang fr \
  --html comparison.html --save-tracking tracking.json
logondigest track tracking.json --id 00000000000000000000000000000001 \
  --owner "Équipe studio" --status in_review --justification "Vérifier les droits effectifs" \
  --next-review 2027-01-15 --out tracking-revu.json
logondigest compare audit-demo.json audit-apres.json --lang fr \
  --tracking tracking-revu.json --html comparison-suivi.html
```

Dans le second audit, le dossier du studio n’a plus d’autorisation correspondante. La correction reste à confirmer. L’ACL du service d’impression est devenue illisible, sa vérification est impossible. L’équipe de rédaction a disparu, ce qui demande de vérifier le périmètre. Six constats évaluables restent identiques et deux ressources restent indéterminées. Une disparition ne clôture jamais le suivi.

Le recouvrement correspond aux 11 ressources communes sur les 13 ressources distinctes, soit 84,6 %. Seules 7 de ces 11 ressources étaient évaluables aux deux dates, soit 63,6 %. Si 100 ACL restent illisibles sur les deux audits, le recouvrement vaut 100 %, la couverture commune vaut 0 % et les 100 constats restent indéterminés. Un avertissement signale un recouvrement nul, une différence de sources ou de paramètres, ou des dates inversées. Les identités ambiguës sont comptées séparément des doublons et exclues de la couverture.

Une décision clôturée dont le constat change passe **À revalider**. Dans la [démo de suivi en anglais](../examples/review.html), sélectionne **Needs review** et **Overdue**, puis déplie **Studio shared folder**. La décision précédente, le responsable, la justification et l’échéance restent visibles.

Utilise `--tracking ancien.json --save-tracking suivant.json` pour conserver l’alerte au prochain audit. Seul un statut explicite via `track --status` permet de la lever. Une permission qui réapparaît puis disparaît dans une nouvelle paire datée demande une nouvelle validation. Rejouer exactement la paire déjà examinée conserve la décision. Les alertes hors périmètre comptent séparément les décisions à revalider et les retards, sans afficher de note privée.

Les filtres par responsable, statut et échéance fonctionnent sur les rapports avec suivi. Le rapport affiche les retards à la date locale d’export ou à celle fixée par `--as-of 2026-12-31`. Régénère le rapport pour actualiser les alertes. Aucun message n’est envoyé.

La comparaison exige deux audits v2 complets provenant du même espace d’identifiants. Le rapport reste lisible pour un audit v1, dont la complétude est inconnue. Un audit marqué partiel reste consultable avec un avertissement et un code de sortie 1. Consulte le [guide du suivi](comparison.md) pour les limites et la reprise des décisions.

## Comprendre les résultats

| Confiance | Interprétation |
| --- | --- |
| **Confirmé** | Dans le rapport ACL, aucune autorisation correspondante n’a été observée sur la liste examinée. Cela ne permet pas de conclure à l’absence de tout accès. |
| **Potentiel** | Une autorisation correspondante existe dans l’ACL. Le propriétaire doit encore vérifier les droits effectifs et le besoin métier. |
| **Indéterminé** | Les informations sont manquantes, hors périmètre, illisibles ou contradictoires. L’absence de preuve ne vaut pas absence de permission. |

Dans la démo, 9 observations sur 12 sont évaluables. Les 3 autres restent dans le dénominateur, ce qui donne **75 % de couverture**. Le rapport ne mesure ni le niveau de sécurité de l’annuaire ni le nombre de vulnérabilités.

## Passer à la version 0.3.0

- La version 0.2.0 refusait les audits avec `context` ou `ambiguous_records`. Mets à jour le lecteur sans retirer ces champs. Les rapports indiquent la date, la source pseudonymisée et les paramètres quand ils sont disponibles.
- Le lecteur ouvre les registres v1 à v3 et écrit en v3. Les sources et réglages doivent correspondre et les dates être cohérentes. Si un ancien registre réel est sans provenance vérifiable, conserve-le à part, initialise un nouveau registre à partir d’un audit complet avec contexte et réexamine les décisions. La comparaison sans suivi reste possible.
- Le JSON de comparaison passe en `logondigest.comparison/2`. Il indique la couverture commune et les identifiants des deux relevés. Les décisions et leur historique restent à part.

## Collecte et export depuis la version 0.2.0

- Le paquet pipx contient les commandes de rapport hors ligne. Les intégrations réseau restent dans le dépôt source.
- L’option `--audit` seule produit un JSON de synthèse avec des identifiants stables. La clé privée locale doit être conservée pour les audits suivants. Un graphe détaillé en parallèle demande `--out`. Les fichiers de suivi et les exports restent sensibles.
- Les mots de passe et jetons passent par une saisie masquée. Les arguments d’authentification secrets et le fichier temporaire d’identifiants ont été supprimés.
- Les certificats sont vérifiés. Une erreur LDAPS arrête l’opération sans repli vers LDAP non chiffré.
- L’option `--no-acl` désactive les lectures SMB, y compris celles des stratégies de groupe. Elle laisse les opérations d’annuaire actives.
- Une ingestion incomplète ou non confirmée renvoie un code d’échec. Le fichier local déjà créé reste disponible.
- Les relations du schéma v1.1.0 décrivent des observations et ne participent plus au calcul automatique de chemins.

La [capture BloodHound CE](assets/bloodhound.png) utilise l’interface 9.11.2 avec des réponses d’API fictives. Elle illustre sept nœuds et six références déclarées. Aucune ingestion réelle n’a été testée.
