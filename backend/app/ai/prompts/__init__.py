"""The texts sent to the language models and to Mentis, as data and not code: the originals ship with the release
(defaults/*.txt), the platform and each tenant may replace them, with versions (docs/DESIGN.md, *Prompts*).

catalog: what each prompt is (its group, variables, conditions, fixed security rules);
template: how a text becomes what is sent; tool_text: the descriptions of a tool, written as one text;
service: versions, activation, and the texts in force for a run."""

from app.ai.prompts.service import ORIGINAL, Prompts, load

__all__ = ["ORIGINAL", "Prompts", "load"]
