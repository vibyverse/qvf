# Style guide for the Vibyverse manuals

Approved on 30 December 2026. It applies to vibe-qc, vibe-viewer,
vibe-sketcher, vibe-scheduler and QVF. The words to use are in the
[term list](TERMS.md).

The source of this guide is `shared/documentation_style/` in
`vibyverse/vibyverse`. Each repository has a copy in `scripts/docs_style/`. Edit
only the source, then copy it with `scripts/sync_documentation_style.py`.

## Language

- Write plain, direct American English. Use short sentences and the active
  voice. Say "you" to the reader and use the imperative for steps. Do not write
  "we" or "I".
- Say what a thing does. Leave out praise ("powerful", "first-class"), filler
  ("simply", "just", "deliberately") and internal words ("lane", "receipt",
  "front door", "fails closed").
- Do not use em or en dashes. Use a comma, a colon, parentheses or a new
  sentence. Write ranges as "2 to 4" and names with a hyphen: Hartree-Fock.
  Code, formulas and published titles are exempt.
- Explain an abbreviation when it first appears on a page.

## Structure of a page

1. **Opening:** one or two sentences that say what the reader can do with the
   page. No version notes, history or advertising before it.
2. **You need:** programs, files and earlier pages.
3. **Steps:** a numbered list if the order matters.
4. **Result:** what the reader should see, with real output or a figure.
5. **Limits:** what does not work, and what has not been tested.
6. **Next:** one to three links.

Leave out a part only if there is nothing to say. Reference pages have the opening, the content and
the limits. A page has one purpose: move release news to the changelog, and
design history to a design note.

## Headings and addresses

- Use sentence case. Name a tutorial or a step after the task: "Save the
  document", not "Document persistence".
- Use one `#` heading per page. The start page has the name of the product.
- Page addresses do not change. If a heading changes, keep its old anchor with
  `(old-anchor)=` on the line above. QVF uses `<a id="old-anchor"></a>`.
- Link text names the target: "see [Installation](installation.md)", not "here".

## Commands and output

- Put shell commands in `sh` blocks without a prompt. Use `powershell` for
  Windows. Put output in a separate `text` block, and introduce it with "You
  should see:".
- Write a placeholder in capitals, as the command help does: `HOST`, `JOBID`,
  `FILE`, `X.Y.Z`. Say what to put there. Do not use `<angle brackets>` in a
  shell command, because the shell reads them as redirections.
- Write interface labels in bold, exactly as the program shows them:
  **Export ▾ → SVG**.
- Every command on a public page must run as written. If it needs something
  special, say so before the block.

## Boxes and figures

| Box | Meaning |
|---|---|
| `note` | Information that some readers need and others can skip |
| `warning` | The reader can lose data, get a wrong result or harm a system |
| `tip` | An easier or faster way that is optional |

Use no other boxes. An `important` box becomes a `warning` or normal text. Do not
start a page with a box. Every figure has a caption that says what to look at,
and an `:alt:` text that describes the picture.

## Numbers, units and methods

- Put a space between number and unit: 0.74 Å, 128 MiB, 298 K. Every energy and
  length has its unit.
- Use the spelling in the term list for methods and basis sets. In commands and
  code, write what the program expects, such as `6-31g*`.
- Do not round, convert or update a number while you edit the text.

## Order of the manual

Every manual has these parts in this order. Leave out a part that does not
apply.

1. Installation
2. Quickstart
3. Tutorials
4. Guides, sorted by task
5. File formats
6. Reference (command line, Python, other interfaces)
7. Troubleshooting
8. How to cite
9. License
10. Project (names and compatibility, changelog, roadmap, contributing)

An installation page has this order: ways to install, what you need, install,
check, options, update, remove.

## Version statements

A version appears once on the start page, in this form: "This manual describes
the current source, **PRODUCT VERSION**." The version comes from the build, never
from the text. On other pages, name a version only if a feature needs it: "from
version 1.0.4".

## German pages (vibe-sketcher)

Use "Sie". Copy interface labels from the German interface. The terms are in the
[term list](TERMS.md#german). A German page has the same content as its English
source, and it is updated in the same merge request.

## What an edit must not change

Scientific statements, numbers, equations, citations, limits and warnings.
Commands, options, file names, API names, program output and error messages.
Released changelog entries, historical records and titles of publications. For a
generated page, change the generator. If a statement looks wrong, report it and
leave it as it is.
