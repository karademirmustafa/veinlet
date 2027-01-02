# Ready parts

What other libraries offer as ready parts, and where a Veinlet page gets the same today. Read from their documentation on 2027-01-02: [shadcn/ui](https://ui.shadcn.com/docs/components) and [Radix Primitives](https://www.radix-ui.com/primitives/docs/overview/releases) for React, [Starwind UI](https://starwind.dev/docs/components/) for Astro, [Thaw 0.4.8](https://docs.rs/crate/thaw/0.4.8/source/src/lib.rs) for Leptos.

`blood-web` is the framework below Veinlet, `web.ui` its optional package of parts. A page pays only for the parts it uses. None of them was tried for this list, except those of `forms`.

## In a form

| Part | shadcn/ui | Radix | Starwind | Thaw | Here | Next step |
|---|---|---|---|---|---|---|
| Field with label, hint and message | Yes | Preview | Yes | Yes | `forms` | |
| Rules from the type, in the browser and on the server | With React Hook Form and Zod | – | – | Rules per field | `forms` | |
| Text, several lines, number | Yes | – | Yes | Yes | `forms` | |
| Select, radio buttons, checkboxes | Yes | Yes | Yes | Yes | `forms` | |
| Repeated rows | With React Hook Form | – | – | – | `forms`, also without WebAssembly | |
| Date | Yes | – | – | Yes | `forms`, with the picker of the browser | VL-141 for a range |
| Form generated from a type | – | – | – | – | Missing | VL-130, VL-131 |
| File | Attachment | – | Drop zone | Yes | Missing in `forms` | VL-133 |
| Long list with search | Yes | – | Yes | Yes | `web.ui` Combobox, without a name in the form | VL-134 |
| Switch, slider, time, color | Switch, slider | Switch, slider | Switch, slider, color | Yes | Missing | VL-142 |
| Password that can be shown, code from a message | Code | Preview of both | Code | – | Missing | VL-139 |

## On the page

| Part | shadcn/ui | Radix | Starwind | Thaw | Here | Next step |
|---|---|---|---|---|---|---|
| Dialog, side sheet | Yes | Dialog | Yes | Yes | `web.ui` Dialog, `View.dialog` | |
| Pop-over | Yes | Yes | Yes | Yes | `web.ui` Popover, `View.popover` | |
| Notification | Yes | Yes | Yes | Yes | `web.ui` ToastQueue | |
| Accordion | Yes | Yes | Yes | Yes | `View.disclosure`, without WebAssembly | |
| Tabs | Yes | Yes | Yes | Yes | `View.tab_button`, `View.tab_panel` | |
| Group of toggles | Yes | Yes | Yes | – | `web.ui` segmented | |
| Sortable list | – | – | – | – | `web.ui` Sortable, with the keyboard too | |
| Text that is edited in place | – | – | – | – | `web.ui` InlineEdit | |
| Table that sorts, filters and turns pages | Yes, with TanStack Table | – | Table, pagination | Table, pagination | Missing | VL-136 |
| Menu, tooltip | Yes | Yes | Yes | Yes | Missing | VL-143 |
| Chart | Yes | – | Yes | – | Missing | VL-144 |
| Card, badge, breadcrumb, progress, skeleton | Yes | In part | Yes | Yes | HTML and your own style | VL-140 shows examples |

The order of the next steps is the one in the [task list](../tools/backlog.json): first what a form needs, then the table, then the rest.
