# Rapport LaTeX — Pronostic de défaillance de roulements

Rapport final du projet (30 pages, en français), mis en page comme le modèle de rapport de l'ENSIT
(page de garde officielle, police Latin Modern, « Chapitre n », filets en haut et en bas de page).
Le PDF compilé est `Rapport_Pronostic_Roulements.pdf`.

## Compiler sur Overleaf

1. Overleaf > **Nouveau projet** > **Importer un projet** > choisir `Rapport_Overleaf.zip`.
2. **Menu** > **Compilateur** : choisir **XeLaTeX** (le fichier `.latexmkrc` le demande déjà).
   pdfLaTeX marche aussi : le résumé arabe est alors inséré comme image (`figures/resume_arabe.pdf`).
3. Cliquer sur **Recompiler** : on obtient le même PDF de 30 pages.

## Ce qu'on modifie le plus souvent

- **Page de garde** : `chapitres/00_titre.tex`, en haut du fichier :
  - noms de l'équipe : `\newcommand{\equipe}{...}`, un nom par ligne, séparés par `\\` ;
  - date de dépôt : `\newcommand{\datedepot}{10-11-2026}` ;
  - l'encadrant est dans le bloc « Encadrement » plus bas.
- **Texte** : un fichier par chapitre dans `chapitres/`, dans l'ordre de `main.tex`.
- **Figures** : dossier `figures/` (elles viennent de `3_figures_rapport.py` dans le projet Python).

## Bibliographie et Zotero

- `references.bib` contient les 25 références, affichées au format IEEE (`\bibliographystyle{ieeetr}`).
- Import dans Zotero : **Fichier** > **Importer…** > `references.bib`.
- Pour ajouter une référence : le connecteur Zotero du navigateur l'enregistre depuis IEEE Xplore ou
  Google Scholar ; ensuite clic droit sur la collection > **Exporter la collection…** > **BibTeX**,
  et remplacer `references.bib`. Dans le texte : `\cite{cle}`.

## Compiler sur son ordinateur

- `latexmk main.tex` (XeLaTeX grâce à `.latexmkrc`),
- ou à la main : `xelatex main`, `bibtex main`, puis `xelatex main` deux fois.

Polices : Latin Modern pour le texte (fournie avec toutes les distributions LaTeX) et Amiri pour
l'arabe (dossier `polices/`, licence libre OFL).
