# Encadrement du projet — méthode et livrables

Ce document rassemble les consignes d'organisation et les attendus des livrables donnés en séance de tutorat. Le contenu technique de ces séances (architecture, LLM, asynchrone, sécurité, tests, regex) est intégré au [guide pédagogique](guide-pedagogique.md). Le calendrier suivi figure dans son annexe L. Pour les modalités officielles (dates, format, durée), la notice élèves sur Moodle fait foi.

## 1. S'organiser : un Scrum simplifié

### Pourquoi itérer

Un code partagé à quatre ou cinq crée des dépendances entre les tâches : le service attend le DAO, l'interface attend le service. La charge varie d'une semaine à l'autre (cours, partiels, vacances). Un semestre est assez long pour perdre le fil. Le scénario à éviter : quatre mois de « on verra », puis tout coder et tout intégrer dans les deux dernières semaines.

En cascade, on spécifie tout, puis on code tout, puis on teste tout : les problèmes (intégration, besoin mal compris, tâche sous-estimée) se découvrent quand il est trop tard. En itératif, chaque boucle courte livre quelque chose d'utilisable, même modeste. On le montre, on récolte du feedback, on ajuste le plan. Le dossier d'analyse se construit lui-même par itérations (typologie v1, prompt v1, diagrammes v1, révisés séance après séance) : un plan qui apprend n'est pas un plan trahi.

### Le vocabulaire minimal

- **Backlog** : la liste unique, ordonnée par priorité, de tout ce qui reste à faire. Le haut est précis et prêt à être pris ; le bas peut rester flou. Elle vit au rythme des revues. Il n'y en a qu'une pour le groupe : ce qui n'est pas au backlog n'existe pas. Format conseillé, la *user story* : « En tant que [qui], je veux [quoi], afin de [pourquoi] », qui force à rester côté besoin.
- **Sprint** : une période courte et bornée (viser deux à quatre semaines selon le calendrier), avec un objectif choisi au départ. Il se termine par quelque chose qui fonctionne. Sa date de fin ne bouge plus : en retard, on réduit le contenu, jamais la borne.
- **Revue** : en fin de sprint, on montre le résultat à la partie prenante, pas seulement entre soi.
- **Rétrospective** : on regarde la façon de travailler. Qu'est-ce qu'on continue, qu'est-ce qu'on arrête, qu'est-ce qu'on essaie ? Une décision concrète, pas dix.

Le cycle d'un sprint : planifier, développer (avec un point d'équipe hebdomadaire), montrer, ajuster.

### Deux phases, une seule méthode

La méthode commence dès la phase d'analyse. Les sprints d'analyse livrent des pièces du dossier (typologie figée, prompt v1 testé, diagrammes, schéma BDD) ; les sprints de développement livrent du logiciel démontrable. Les rituels restent les mêmes.

### Les rôles à la taille du groupe

- **Tous développeurs** : chacun code, teste et relit. Les spécialités sont bienvenues, les monopoles non : au moins deux personnes doivent comprendre chaque brique.
- **Le backlog appartient au groupe** : pas de Product Owner désigné, les priorités se décident ensemble à la planification.
- **Les deux rôles de la notice**, à ne pas cumuler : un **chef de projet** (il anime, convoque les rituels, parle à l'encadrant ; il fait décider le groupe, il ne décide pas seul) et un **leader technique** (référent git, v0, déblocages).

La responsabilité est collective : c'est le groupe qui livre.

### Le tuteur comme partie prenante

Le tuteur incarne l'utilisateur d'Anonymia : l'agent qui a des documents à caviarder. On peut lui demander de réagir à ce qu'on montre en revue, de clarifier un besoin ambigu du sujet, de dire ce qui lui serait le plus utile ensuite. Il n'écrit pas le backlog, n'arbitre pas les choix techniques (l'architecture appartient au groupe) et ne valide pas en continu : son avis est un feedback, pas une note. À chaque fin de sprint, lui montrer quelque chose qui tourne.

### Estimer et découper

- **La maille est une séance** de deux à quatre heures. Une tâche plus grosse se redécoupe avant d'être commencée. « Faire F3 » est au mieux un objectif de sprint, pas une tâche.
- **Estimer en S / M / L**, en tailles relatives plutôt qu'en heures : comparer est plus fiable que chiffrer, et les débutants se trompent d'un facteur deux ou trois.
- **Une tâche inestimable** signale un manque de connaissance : une courte exploration bornée dans le temps (*spike*), puis on estime.
- **Découper vertical** : une tranche fine qui traverse les couches et se démontre, plutôt que « toute la BDD » puis « tout le service ».

### Les rituels : environ deux heures par sprint

| Rituel | Durée | Contenu |
|---|---|---|
| Planification | 45 min | Objectif du sprint, date de fin, tâches choisies et réparties |
| Point d'équipe | 15 min / semaine | Chacun : ce que j'ai fait, ce que je prévois, ce qui me bloque |
| Revue | 30 min | Montrer ce qui est fini |
| Rétrospective | 15 min | Continuer, arrêter, essayer, et une décision concrète |

Moins de 5 % du temps du projet, contre des journées perdues en malentendus et en travail en double.

### Le point hebdomadaire de l'école

La notice l'exige chaque jeudi soir au plus tard, hors vacances : un fichier `YYYY.MM.DD-semaineN.md` dans `doc/suivi` du dépôt git, avec par personne les tâches accomplies et les heures passées, ainsi qu'un backlog (prioritaires et secondaires). Un oubli ou un retard est pénalisé. « ras » suffit pour une semaine sans activité ; une tâche en cours prend le suffixe `WIP`. Caler le point d'équipe le mercredi ou le jeudi et écrire le fichier séance tenante : le suivi exigé devient le sous-produit gratuit de la méthode.

Même logique pour le diagramme de Gantt du dossier : il porte le macro (phases, rendus, soutenance), les sprints portent le contenu. Faire coïncider chaque jalon avec une fin de sprint et le remettre à jour à chaque planification. Un Gantt révisé est un outil de pilotage ; un Gantt jamais rouvert n'est qu'un dessin.

### Quatre façons connues d'échouer

- **Le tunnel** : chacun code de son côté, l'intégration est prévue « à la fin ». Elle prend trois semaines et révèle des incompatibilités partout.
- **Une personne, une couche** : « toi la BDD, toi l'API, toi le front ». Rien ne s'assemble, et la moindre absence bloque tout le monde. Découper par fonctionnalité, pas par personne.
- **Le héros** : le plus à l'aise code tout, les autres décrochent, jusqu'à la soutenance où chacun doit expliquer le code.
- **La méthode fantôme** : le tableau est créé en semaine 1, puis plus personne ne l'ouvre.

Tous ces échecs se voient à la revue de sprint, à condition qu'elle ait lieu.

### Le premier sprint

1. Constituer le backlog initial : les pièces du dossier en tâches précises, les cinq fonctionnalités en gros grain, ordonnés ensemble.
2. Choisir un objectif modeste : une pièce du dossier finie et montrable.
3. Fixer la date de fin en regardant le vrai calendrier, puis ne plus y toucher.
4. Caler le point d'équipe hebdomadaire et aligner les jalons du Gantt sur les fins de sprint.
5. Outiller sans en faire trop : une issue par tâche, un tableau « à faire / en cours / fini », un jalon (*milestone*) par sprint. L'outil importe moins que l'usage.

Références : [The Scrum Guide](https://scrumguides.org) (treize pages, disponible en français) et le [manifeste agile](https://agilemanifesto.org).

## 2. Le dossier d'analyse

Format : un PDF de 10 à 15 pages annexes comprises, déposé sur Moodle (LaTeX non obligatoire) et noté par l'encadrant avec retour. La limite de pages est une contrainte de concision : chaque page doit mériter sa place. Le dossier spécifie ; aucun code n'y est attendu.

### Checklist 1 — Le métier du caviardage

- La typologie des PII figée : types retenus, cas-limites tranchés, exclusions assumées (guide, annexe A).
- Une règle de décision défendable pour chaque type discutable des cercles 2 et 3.
- Le vocabulaire exact : masquage, pseudonymisation, anonymisation, et ce que fait chaque stratégie de F3.
- Le contrat de relecture humaine : aucun détecteur n'a un rappel parfait, et le dossier le dit.

### Checklist 2 — Les deux détecteurs, spécifiés

- Les exigences du prompt système : types énumérés, format de sortie, interdits de sécurité, langue. Le prompt rédigé n'est pas attendu.
- Le détecteur regex spécifié en mots : forme de chaque type, jeux d'essai, arbitrage faux positifs / faux négatifs (guide, annexe F).
- Le choix *text-first* expliqué en quelques lignes : pourquoi le LLM renvoie du texte et pas des positions.
- Les règles de validation de sortie : que deviennent un JSON invalide, un type inconnu, un texte introuvable, un texte sans caractère alphanumérique, deux spans qui se chevauchent ?
- Le protocole de réglage : paramètres testés, plages pressenties, métrique, jeu d'essai. Aucune valeur figée, puisque rien n'est encore mesuré.

### Checklist 3 — L'architecture et la persistance

- Le découpage en couches justifié : la règle de dépendance, et ce que chaque couche s'interdit de connaître.
- Les deux interfaces argumentées : pourquoi là, et pourquoi pas ailleurs.
- Le diagramme de classes conforme (voir ci-dessous).
- Le schéma BDD et ses choix : les tables de F1 et F4, le substitut au contenu brut (un hash), le sort des données d'un utilisateur supprimé tranché en une phrase.

### Checklist 4 — Les dynamiques, la sécurité, les tests

- Deux diagrammes de séquence : le flux nominal avec la simultanéité des détecteurs visible, et le mode dégradé (qui capture l'échec, ce qui est journalisé, ce que reçoit l'utilisateur).
- Le timeout choisi et justifié, et l'avertissement affiché en mode regex seul.
- F5 en trois couches (prompt strict, `InjectionFilter`, `OutputVerifier`), avec l'arbitrage bloquer / journaliser défendu et la référence OWASP LLM01.
- La stratégie de test : ce qui sera testé, et comment le LLM sera remplacé.

### Checklist 5 — Les pièces transverses (notice élèves)

- Le planning détaillé (Gantt), jalons alignés sur les fins de sprint.
- La liste des composants : rôle, dépendances, temps de développement prévu, priorité.
- La description des fonctionnalités et des principaux endpoints.
- Une priorisation des tâches ; un backlog est une bonne façon de l'exposer, pas une obligation.

Le piège classique : soigner le cœur technique et bâcler les pièces transverses, qui sont explicitement exigées et notées.

### La modélisation UML

La notice exige trois familles de diagrammes, et le formalisme est noté au dossier comme au rapport final :

- **cas d'utilisation** (qui) : les acteurs et ce qu'ils peuvent faire ; les cinq fonctionnalités obligatoires s'y retrouvent, et la frontière du système se voit ;
- **classes** (de quoi) : la structure, rendue lisible couche par couche ;
- **séquence** (comment) : le processus cœur de métier, la détection.

Un diagramme sans légende ni commentaire ne compte pas : chaque figure est numérotée, titrée et suivie du paragraphe qui la lit. Un seul niveau d'abstraction par figure ; si elle ne tient pas sur une page, ce sont deux diagrammes. Arborescence, diagramme de classes et schéma BDD doivent raconter la même histoire.

**Le diagramme de classes doit montrer :**

1. les entités du domaine avec leurs attributs typés ;
2. les interfaces notées comme telles (`«interface»`) : détecteurs, stratégies, client LLM, repositories ;
3. les réalisations reliées à leur interface en flèche pointillée ;
4. des services qui ne dépendent que des interfaces ;
5. une légende des couches, qui matérialise la règle de dépendance.

Le piège : une flèche en trait plein `DetectionService → LLMDetector` dit que l'interface est décorative.

**Lire un diagramme de séquence** : la ligne de vie est un participant et le temps descend ; la barre d'activation montre qu'il travaille (deux barres qui commencent ensemble = simultanéité) ; la flèche pleine est un appel ; la flèche en pointillés est un retour. Les confondre est l'erreur la plus fréquente.

## 3. Lancer le développement

Le dossier fournit déjà le backlog v1 (qui devient le backlog réel et va bouger), la liste des composants (dont les priorités et dépendances donnent l'ordre d'attaque) et les diagrammes (qui tiennent lieu de spécification). Un écart entre le dossier et le code final n'est pas une faute ; un écart non expliqué en est une. Noter les décisions au fil de l'eau : le rapport final s'écrit dès ce moment.

**Le premier sprint de développement suit un fil qui traverse toutes les couches** : une fonctionnalité minuscule mais complète, de l'interface à la base. Elle installe l'architecture pour de vrai (couches, injection, dépôt, base) ; une fois le fil passé, le reste se greffe. Elle se démontre en trois minutes, sans « il manque juste » : c'est le critère de fin de sprint. Avant de commencer, écrire quatre lignes : l'objectif (le fil choisi, avec ce qui est hors périmètre), la date de fin, la répartition en tranches verticales avec l'animateur du sprint, et le créneau du point hebdomadaire.

## 4. L'immersion

Trois jours de développement massé, sans cours : la denrée la plus rare du semestre. La règle : ce qui est annoncé le premier matin est démontré le dernier soir ; entre les deux, on peut réduire un objectif, jamais repousser l'échéance.

- **Le lancement** : une revue d'avancement de dix minutes par groupe, en démo depuis sa machine et non en slides (ce qui ne tourne pas ne compte pas). Situer chaque fonctionnalité obligatoire (faite, entamée, pas commencée) et nommer le blocage principal. Cette revue est une répétition du format de la démo de soutenance.
- **Les objectifs** : deux à trois, pas plus, écrits et déposés avant midi. Un objectif est un résultat, pas une activité (« travailler sur F4 » n'est pas vérifiable). Il est démontrable sans explication préalable, vertical, et porte d'abord sur les fonctionnalités obligatoires.
- **Solliciter le tuteur** : chercher quinze minutes d'abord ; formuler la question avec ce qui a été tenté (« j'attends X, j'obtiens Y, j'ai essayé Z ») ; attendre des indices plutôt que des réponses ; signaler tôt un objectif qui déraille (au plus tard à mi-parcours) pour le réduire ensemble.
- **Le bilan** : chaque objectif est démontré et déclaré atteint, partiel (montrer ce qui tourne et dire précisément ce qui manque) ou abandonné (respectable si la raison est bonne). Ce qui s'évalue, c'est la justesse des estimations et l'honnêteté du bilan, pas le nombre d'objectifs atteints. Une rétrospective éclair de quinze minutes conclut.

## 5. Le rapport final et la soutenance

Le fil rouge de la fin de projet : finir juste, pas finir tout. Un projet modeste, exact et maîtrisé bat un projet ambitieux et fragile.

### Le rapport final

Il est le récit exact de ce qui a été construit, pas de ce qu'on aurait voulu construire :

- le réalisé fonctionnalité par fonctionnalité : ce qui tourne, ce qui tourne partiellement, ce qui n'a pas été fait ;
- l'architecture telle qu'elle est, avec des diagrammes mis à jour : le code fait foi, pas l'intention initiale ;
- les écarts assumés depuis le dossier, et pourquoi ;
- le bilan d'organisation : sprints tenus ou non, estimations justes ou non, ce qu'on referait autrement.

Le lecteur confronte d'abord le rapport au code. Un diagramme que le code contredit, une fonctionnalité « terminée » qui plante, un test décrit qui n'existe pas coûtent double : le point, et la confiance dans tout le reste. À l'inverse, « F5 filtre les injections du corpus adversarial mais pas les reformulations » est une phrase modeste, exacte et défendable. La dernière relecture se fait code ouvert à côté, chacun relisant une partie écrite par un autre.

### La soutenance

- Le jury a lu le rapport : la soutenance montre ce qu'un document ne peut pas montrer, le produit qui tourne et l'équipe qui le maîtrise.
- La matière de l'exposé, ce sont les choix et leurs arbitrages (pourquoi deux détecteurs, pourquoi ce timeout, pourquoi bloquer plutôt que journaliser), pas la liste des faits.
- La maîtrise est partagée : les questions tombent sur n'importe qui. « C'est X qui a fait ça » est la pire réponse possible.
- Le temps se tient : un exposé qui déborde ampute les questions, où se gagnent des points.

**La démo se prépare comme un test.** Elle est écrite (un scénario pas à pas : texte d'entrée, stratégie, ce qu'on montre), répétée deux fois et chronométrée sur la machine et le réseau du jour, et doublée d'un plan B enregistré (captures ou vidéo) si le réseau ou le LLM lâche. Une idée : provoquer volontairement la panne du LLM pendant la démo. Montrer le mode dégradé qui fonctionne transforme le plus gros risque en meilleur argument.

### Prioriser les dernières semaines

Une règle à trois niveaux, appliquée à chaque arbitrage :

1. **L'exactitude du rapport et les fonctionnalités obligatoires finies** : le socle de la note, non négociable.
2. **Le soin du code** : architecture en couches respectée, commentaires utiles, tests qui passent.
3. **Les fonctionnalités optionnelles** : seulement quand les deux premiers niveaux sont assurés. Une optionnelle ne compense jamais une obligatoire absente ni un rapport faux.

En situation : on ne finit pas FO2 presque prête si F4 n'écrit pas encore son audit ; on ne commence pas une optionnelle avant d'avoir payé la dette de niveau 2 ; une soirée se passe à relire le rapport plutôt qu'à avancer FO1 ; une optionnelle à moitié faite se retire proprement plutôt que de laisser un bouton qui plante en démo. La question qui tranche tout : « qu'est-ce qui coûte le plus de points si c'est absent ou faux le jour de la soutenance ? ». À partir de ce moment, le périmètre du rendu est figé et ne grandit plus. Prévoir une répétition générale dans les conditions du jour J.

Côté priorités de fonctionnalités, la même logique vaut dès le début : les optionnelles viennent après les obligatoires, jamais à leur place. Leur coût est très inégal : FO1 (NER spaCy) est abordable, FO2 (anonymisation directe) et FO3 (juge d'injection) sont modérées, FO4 (console d'exploration) est la plus ambitieuse.
