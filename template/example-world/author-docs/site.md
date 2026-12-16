---
id: topic_site
kind: TOPIC
title: The Public Site
name_status: working
status: agreed
engine: false
tags: []
---

# The Public Site

**Summary:** The demo world's site: what it is for, and the `site-vocabulary` block the exporter
reads — which tags earn an index page, which words must never appear on a public page, and which
thread names are ordinary vocabulary. The mechanism is the kit's `worldkit-docs/site-publishing.md` §3.3.

## 1. Purpose and audience

- **Audience:** players about to run the demo, and readers curious what the kit does.
- **Purpose:** show the smallest complete world the tools can run, and teach the site's shape.
- **The codex repository stays private.** This is the kit's teaching fixture, not a published setting.

## The site vocabulary

```site-vocabulary
published_tags: [ferry, debt, town]

keystones: []

plot_web_surfaces: []
# The player-facing tone statement (the landing page and About). Ours: it is a promise we make to a
# reader, taken from the world's own tone statement.
what_to_expect:
  - "The world is broken and stays broken. Your victories decide who survives, not whether the world heals."
  - "Scarcity is the real enemy. Water, food and safety are short, and ordinary people do shameful things to get them."
  - "Magic costs. It is regional and expensive; it takes something from the caster and scars the land."
  - "The gods are real and mostly hungry. Faith is a transaction. The comfort people actually get is from each other."
  - "The horror is quiet. It is usually people, and it is often something you notice before anyone explains it."
  - "Choices are between bad options. There is no clean path. Survival is a legitimate goal."
  - "There is beauty here, and it is usually a trap. There is also real joy - food, music, love, the taste of clean water - and it is worth protecting."

# How our tags read on a page. A tag with no entry falls back to its title-cased slug.
tag_labels:
  ferry: The Dust Ferrymen
  debt: Debt and Surety
  town: Dustport
```

## Links

[[the-ferrymans-debt]]
