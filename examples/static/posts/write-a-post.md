---
title: Write a post
date: 2027-01-02
description: A post is one Markdown file in this folder.
---
Add a file to `examples/static/posts`. Its name is its address, and its header needs a title, a date and a description.

| Name | Example |
|---|---|
| `title` | Write a post |
| `date` | 2027-01-02 |
| `description` | A post is one Markdown file. |

```sh
blood run static_site.main
```

> [!NOTE]
> A mistake in the header stops the build and names the file and the line.
