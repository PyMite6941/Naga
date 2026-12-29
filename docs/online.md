---
title: Go online
description: Put a Naga program on the internet
---

# Go online

Normally, only your own computer can open your program. `--online` lets everyone in, at one web address:

```
naga app.naga --online example.com
```

## You need HTTPS

Without it, anyone in between can read passwords. Naga doesn't do HTTPS itself, so put it behind something that does.

**With a hosting company.** Many of them run a Python program from a GitHub repo, add HTTPS, and choose the port in a setting called `PORT`, which Naga reads. Use these commands, with the address they give you:

```
curl -fsSL https://raw.githubusercontent.com/PyMite6941/Naga/main/install.sh | sh -s && ~/.local/bin/naga install
~/.local/bin/naga app.naga --online your-app.example.com
```

Leave out `naga install` if you have no `naga.json`. You can also upload a program that you made with `naga build` on the same kind of computer. Put your keys in the company's settings page, not in the repo.

**With your own server.** [Caddy](https://caddyserver.com) gets HTTPS by itself. This is its whole `Caddyfile`:

```
example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Block port 8000 in the firewall, so visitors can only come through Caddy.

## Before you share the link

- [ ] **Every private func in the backend checks who is asking**, with [`accounts.who(token)`](libraries.md#accounts). Anyone can call any func in the backend that your page calls, with any values, without using your page.
- [ ] **Every value has a type**, so the wrong kind is refused:

```naga
func backend() {
    func save(name: str, age: num) {
        if age < 0 or age > 150 { fail("that isn't an age") }
        print(name)
    }
}

func frontend() {
    save("Ana", 12)
}
```

- [ ] **AI is behind a log in**, or strangers can spend your money.
- [ ] **A cart or a choice can be in a `private let`, but a secret can't.** That variable belongs to a browser, not to someone who logged in. Use `accounts.who` to know who it is.
- [ ] **`.env`, `accounts.json`, `*.table`, `*.saved.json` and your data files aren't in the repo.** Add them to `.gitignore`. A folder from `naga new` already has most of them there.
- [ ] **It runs with `naga app.naga`, not with `naga watch`.** Watching is for while you're making it.
- [ ] **You have a copy of your data.** Some hosting companies delete files each time the program restarts.

## What Naga does for you

- Visitors can only call the funcs in the backend that your page calls. Everything else gives "not found".
- Requests over 1 MB are refused, and so is more than 120 requests a minute from one visitor.
- Slow visitors are cut off after 30 seconds.
- Text is always shown as text, so nobody can put code in your page through a message.
- Requests from other websites are refused.
- If you use `private let`, visitors get one cookie with a random number. JavaScript can't read it, it's only sent over HTTPS, and it's gone after a day. It isn't used to follow anyone. Without a `private let`, there's no cookie.

Naga is young, and nobody outside the project has checked its security yet. Don't use it for anything where a mistake would really hurt someone.
