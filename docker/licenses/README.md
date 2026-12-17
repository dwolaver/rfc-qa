# Licences and terms shipped in the image

The image copies this folder to `/usr/share/licenses/rfc-qa/`. It holds what the parts it ships
don't carry themselves. Licence files that come with the base image, Ollama's libraries and the
Python packages stay where they are installed.

| File | What it is | Source | SHA-256 of the source |
| --- | --- | --- | --- |
| `gemma/TERMS_OF_USE.md` | The Gemma Terms of Use, last modified April 1, 2026, which cover EmbeddingGemma's weights | <https://gemma.ai/resources/terms.md.txt>, copied 2026-12-16 | `62ecf72b0b40271d6ef66d49368be0cfafe66ecb3b98a39ef0e9746af5983ba3` |
| `gemma/PROHIBITED_USE_POLICY.md` | The Gemma Prohibited Use Policy, last modified February 21, 2024 | <https://gemma.ai/resources/prohibited-use.md.txt>, copied 2026-12-16 | `d3ef3b21a7c5c291b15fcdbc1de75505d2e98ffd8b6f7fe191fcb0a9de4c4dfc` |
| `gemma/NOTICE` | The notice Section 3.1 of the terms requires | Section 3.1 of the terms above | |
| `ollama/LICENSE` | Ollama's MIT License, which its release archive doesn't include | <https://github.com/ollama/ollama/blob/v0.40.12/LICENSE> | `5934ed2ce0d15154bcdb9c85203210abac0da4314af34081e36df4599f90b226` |
| `sqlite-vec/LICENSE-MIT` | `sqlite-vec`'s MIT License, which its wheel doesn't include | <https://github.com/asg017/sqlite-vec/blob/v0.1.9/LICENSE-MIT> | `6ce72bbe12d975bd5286e5ab0a064c069693300c47bccbc57bec18485f1621ea` |
| `sqlite-vec/LICENSE-APACHE` | `sqlite-vec`'s Apache License 2.0, its other licence | <https://github.com/asg017/sqlite-vec/blob/v0.1.9/LICENSE-APACHE> | `a38070a94d4afd9cd710e3ce67bd1de78097cfe1784c1f0109ac95d3c196bfdc` |

The two Gemma texts are each the source's text word for word, after a heading that says where it
came from. They were checked against the text of the HTML pages, too. The licences are the files at
their release tags, unchanged.

The Markdown copies were taken because the pages can change while the weights' hash stays pinned.
The weights themselves bundle an older copy of the terms, from March 2025. When the pages change,
copy them again and update this table.
