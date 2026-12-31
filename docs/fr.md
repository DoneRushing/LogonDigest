# LogonDigest · Guide français

[Accueil](../README.md) · [Exemple JSON](../examples/audit.json) · [Limites](evidence.md) · [Sécurité](../SECURITY.md)

LogonDigest aide à vérifier les permissions déclarées sur des objets Active Directory et des chemins référencés à l’ouverture de session. Le rapport distingue ce que l’ACL permet d’observer et ce qui demande une vérification complémentaire.

## Essayer la démo

Depuis le dépôt, avec Python 3.10 à 3.14 et pipx, lance les commandes suivantes.

```sh
pipx install .
logondigest demo --lang fr --html report-fr.html --json audit-demo.json
```

Ouvre `report-fr.html` dans un navigateur. Les filtres sélectionnent un niveau de confiance. Chaque ligne se déplie pour afficher la vérification conseillée. Aucune connexion au domaine ou à BloodHound n’est nécessaire.

Pour relire un rapport, utilise `logondigest report audit-demo.json --lang fr --html report-relecture.html`. Choisis un nouveau nom à chaque export. Les fichiers existants restent intacts.

## Comprendre les résultats

| Confiance | Interprétation |
| --- | --- |
| **Confirmé** | Dans le rapport ACL, aucune autorisation correspondante n’a été observée sur la liste examinée. Cela ne permet pas de conclure à l’absence de tout accès. |
| **Potentiel** | Une autorisation correspondante existe dans l’ACL. Le propriétaire doit encore vérifier les droits effectifs et le besoin métier. |
| **Indéterminé** | Les informations sont manquantes, hors périmètre, illisibles ou contradictoires. L’absence de preuve ne vaut pas absence de permission. |

Dans la démo, 9 observations sur 12 sont évaluables. Les 3 autres restent dans le dénominateur, ce qui donne **75 % de couverture**. Le rapport ne mesure ni le niveau de sécurité de l’annuaire ni le nombre de vulnérabilités.

## Ce qui change avec la version 0.2.0

- Le paquet pipx contient les commandes de rapport hors ligne. Les intégrations réseau restent dans le dépôt source.
- L’option `--audit` du script source produit un JSON de synthèse avec des numéros locaux. Le graphe OpenGraph et les fichiers LDIF peuvent encore contenir des identifiants sensibles.
- Les certificats sont vérifiés. Une erreur LDAPS arrête l’opération sans repli vers LDAP non chiffré.
- L’option `--no-acl` désactive les lectures SMB, y compris celles des stratégies de groupe. Elle laisse les opérations d’annuaire actives.
- Une ingestion incomplète ou non confirmée renvoie un code d’échec. Le fichier local déjà créé reste disponible.
- Les relations du schéma v1.1.0 décrivent des observations et ne participent plus au calcul automatique de chemins.

La [capture BloodHound CE](assets/bloodhound.png) utilise l’interface 9.11.2 avec des réponses d’API fictives. Elle illustre sept nœuds et six références déclarées. Aucune ingestion réelle n’a été testée.
