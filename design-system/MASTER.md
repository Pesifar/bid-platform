# 智能标书平台 — Design System (UI UX Pro Max)

**Direction:** 精炼现行风格 — Trust & Authority + Minimalism (B2B / 政企招投标)。
保留 slate + 蓝的专业身份，整体更精致：浅色侧边栏、柔和分层阴影、清晰层级与留白。

## Color Tokens

| Token | Value | Use |
|-------|-------|-----|
| Background | `#F5F7FA` | App canvas |
| Surface | `#FFFFFF` | Cards, sidebar |
| Surface-2 | `#F1F5F9` | Muted fills, table head, hover |
| Border | `#E7ECF2` | Hairline dividers |
| Border-strong | `#D6DEE8` | Hover/emphasis borders |
| Text | `#0F172A` | Primary text |
| Text-muted | `#5B6B80` | Secondary text |
| Text-subtle | `#94A3B8` | Labels, captions |
| Primary | `#1E293B` | Dark UI / brand |
| Accent / CTA | `#2563EB` | Primary actions, links, active nav |
| Accent-soft | `#EEF4FF` | Active nav background, logo tint |
| Accent-ring | `rgba(37,99,235,0.18)` | Focus rings |
| Success | `#059669` · Warning `#D97706` · Danger `#DC2626` | Semantic states |

## Typography
Plus Jakarta Sans (400/500/600/700/800) + Noto Sans SC (CJK). Headings 700 with `-0.01em` tracking; numbers use tabular figures.

## Elevation
`--shadow-xs / -sm / (default) / -md` — a single consistent scale. Cards use `-sm`; hover lifts to default. No random shadow values.

## Radius
`--radius-sm 8px` (buttons, inputs, nav) · `--radius 12px` (cards) · `--radius-lg 16px`.

## Sidebar (key change)
Light surface (white) with hairline border. Nav items: muted text → `surface-2` hover; **active** = `accent-soft` bg + accent text + 3px left accent bar. Footer logout turns red on hover.

## Effects
200ms `cubic-bezier(0.4,0,0.2,1)` transitions. Buttons get 1px press translate. Global `:focus-visible` 2px accent outline. Respects `prefers-reduced-motion`.

## Avoid
Playful UI · emoji icons · AI purple gradients · dark mode by default · glassmorphism · random shadow/radius values.
