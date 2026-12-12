// Class-level report; statements are converted from Markdown by Pandoc.
#let data = json(sys.inputs.at("report-data-path"))
#let ink = rgb("#193b35")
#let muted = rgb("#61756d")
#let accent = rgb("#187452")
#let line-color = rgb("#d9e5df")

#set page(
  paper: "a4",
  margin: (x: 2cm, top: 2cm, bottom: 1.8cm),
  header: context [
    #text(size: 8pt, fill: muted, weight: "bold")[Bilan de correction pour la classe]
    #h(1fr)
    #text(size: 8pt, fill: muted)[#datetime.today().display("[day]/[month]/[year]")]
    #v(3pt)
    #line(length: 100%, stroke: 0.5pt + line-color)
  ],
  footer: context [
    #line(length: 100%, stroke: 0.5pt + line-color)
    #v(4pt)
    #text(size: 8pt, fill: muted)[Synthèse des corrections]
    #h(1fr)
    #text(size: 8pt, fill: muted)[#counter(page).display("1 / 1", both: true)]
  ],
)
#set text(font: ("TeX Gyre Pagella", "DejaVu Sans"), size: 10.5pt, lang: "fr", fill: ink)
#set par(leading: 0.7em)

#let stat(label, value) = [
  #text(size: 12pt, fill: muted, weight: "bold")[#label]
  #v(2pt)
  #text(size: 15pt, fill: ink, weight: "bold")[#text(value)]
]
#let lines(source) = {
  for (index, item) in source.split("\n").enumerate() {
    if index > 0 { linebreak() }
    text(item)
  }
}
#let quote-block(content) = block(
  width: 100%,
  stroke: (left: 1.5pt + rgb("#8ca49d")),
  inset: (left: 8pt, y: 3pt),
)[#content]
#let horizontal-rule = line(length: 100%, stroke: 0.5pt + rgb("#b8c8c3"))
#let feedback(source) = block(
  width: 100%,
  breakable: true,
  fill: rgb("#f3f8f5"),
  stroke: (left: 2pt + accent),
  inset: (x: 11pt, y: 9pt),
  radius: 2pt,
)[
  #eval(
    source,
    mode: "markup",
    scope: (blockquote: quote-block, horizontalrule: horizontal-rule),
  )
]

#let panel(title, content, shade, rule) = block(
  width: 100%,
  breakable: true,
  fill: shade,
  stroke: (left: 2pt + rule),
  inset: (x: 11pt, y: 9pt),
  radius: 2pt,
)[
  #text(size: 8pt, weight: "bold", fill: rule)[#title]
  #v(4pt)
  #eval(
    content,
    mode: "markup",
    scope: (blockquote: quote-block, horizontalrule: horizontal-rule),
  )
]

#text(size: 9pt, fill: accent, weight: "bold")[SYNTHÈSE PÉDAGOGIQUE]
#v(6pt)
#text(size: 24pt, weight: "bold")[Résumé du correcteur]
#v(3pt)
#text(size: 14pt, fill: muted)[#text(data.titre)]
#v(14pt)

#block(width: 100%, breakable: false)[
  #text(size: 16pt, weight: "bold")[Appréciation globale de la classe]
  #v(8pt)
]
#panel("Appréciation globale", data.appreciation_globale, rgb("#edf5f8"), rgb("#356b8b"))
#v(16pt)

#text(size: 16pt, weight: "bold")[Graphiques du bilan]
#v(3pt)
#text(size: 9pt, fill: muted)[Illustrations générées depuis les données actuelles de la classe.]
#v(8pt)
#if data.graphiques.len() > 0 {
  grid(
    columns: (1fr, 1fr),
    column-gutter: 12pt,
    row-gutter: 10pt,
    ..data.graphiques.map(graph => block(width: 100%, breakable: false)[
      #text(size: 8.5pt, weight: "bold", fill: muted)[#text(graph.titre)]
      #v(4pt)
      #image(graph.fichier, width: 100%)
    ])
  )

} else [
  #text(size: 9pt, fill: muted)[Aucun graphique disponible.]
]
#v(16pt)

#block(width: 100%, fill: rgb("#edf5f0"), inset: 14pt, radius: 3pt)[
  #grid(
    columns: (1fr, 1fr, 1fr, 1fr),
    gutter: 10pt,
    stat("COPIES", data.nombre_copies),
    stat("COMPLÈTES", data.copies_completes),
    stat("INCOMPLÈTES", data.copies_incompletes),
    stat("BARÈME", data.bareme_total + " pts"),
  )
]
#v(10pt)
#text(size: 9pt, fill: muted)[Notes globales des copies entièrement notées, sur #text(data.bareme_total) points.]
#v(5pt)
#grid(
  columns: (1fr, 1fr, 1fr), gutter: 12pt,
  stat("MINIMUM", data.minimum),
  stat("MOYENNE", data.moyenne),
  stat("MAXIMUM", data.maximum),
)
#v(15pt)
#text(size: 16pt, weight: "bold")[Analyse par question]
#v(3pt)
#text(size: 9pt, fill: muted)[Les statistiques utilisent toutes les notes disponibles, y compris les copies incomplètes.]
#v(10pt)

#if data.questions.len() == 0 [
  #text(fill: muted)[Aucune question disponible.]
]
#for question in data.questions {
  block(width: 100%, breakable: false, sticky: true)[
    #text(size: 14pt, weight: "bold")[#text(question.titre)]
    #h(1fr)
    #text(size: 14pt, weight: "bold", fill: muted)[Total sur #text(question.points) points]
    #v(6pt)
    #grid(
      columns: (1fr, 1fr, 1fr), gutter: 12pt,
      stat("Minimum", question.minimum),
      stat("Moyenne sur " + question.points, question.moyenne),
      stat("Maximum", question.maximum),
    )
    #v(5pt)
    #text(size: 11pt, fill: muted)[#text(question.nombre_notes) notes · #text(question.nombre_commentaires) commentaires sur #text(question.nombre_corrections) corrections]
  ]
  if question.enonce != "" {
    v(5pt)
    panel("Énoncé", question.enonce, rgb("#eef3f6"), rgb("#356b8b"))
  }
  if question.corrige != "" {
    v(5pt)
    panel("Correction", question.corrige, rgb("#edf8f1"), rgb("#207a50"))
  }
  if question.appreciation != "" {
    v(6pt)
    panel("Synthèse des appréciations", question.appreciation, rgb("#fdf0ef"), rgb("#ba3835"))
  }
  v(14pt)
  line(length: 100%, stroke: 0.5pt + line-color)
  v(8pt)
  pagebreak()
}
