---
title: Objects
description: Classes in Naga, objects that cross the network, and objects that draw themselves
---

# Classes and objects

```naga
class Dog {
    let name
    let tricks = []

    func learn(trick) { push(self.tricks, trick) }

    func say() { return self.name + " knows " + str(len(self.tricks)) + " tricks" }
}

func backend() {
    let rex = Dog("Rex")
    rex.learn("sit")
    print(rex.say())
}
```

- `let` makes a variable that every object has its own copy of. `func` makes a function that belongs to the object.
- `self` is the object itself, like in Python. You don't list it as a parameter.
- `Dog("Rex")` makes an object. The values fill the variables from top to bottom, and the ones with a first value can be left out. There's no `new`.

## Side by side

| | Python | Java | JavaScript | Naga |
|---|---|---|---|---|
| Make a class | `class Dog:` | `class Dog { }` | `class Dog { }` | `class Dog { }` |
| Build on another | `class Dog(Animal):` | `class Dog extends Animal` | `class Dog extends Animal` | `class Dog extends Animal` |
| A variable | `self.name = name` | `String name;` | `name;` | `let name` |
| The object itself | `self` | `this` | `this` | `self` |
| When it's made | `def __init__(self, x):` | `Dog(String x) { }` | `constructor(x) { }` | `func init(x) { }`, only if you need it |
| The one above | `super().say()` | `super.say()` | `super.say()` | `super.say()` |
| Make an object | `Dog("Rex")` | `new Dog("Rex")` | `new Dog("Rex")` | `Dog("Rex")` |

Every variable has to be at the top of the class. That's how Naga finds a typing mistake before your program runs:

```
error on line 5: 'Dog' doesn't have 'nmae'. Add it at the top of the class: let nmae = null
```

## init and extends

Write `init` when something has to happen while the object is made:

```naga
class Animal {
    let name
    func sound() { return "..." }
    func say() { return self.name + " says " + self.sound() }
}

class Puppy extends Animal {
    func init(name) { self.name = name + " junior" }
    func sound() { return "woof" }
}

func backend() {
    print(Puppy("Rex").say())
}
```

This prints `Rex junior says woof`: `say` comes from `Animal`, and uses the `sound` of `Puppy`.

## Objects on both sides

A class outside `func frontend()` and `func backend()` works on both sides. Its objects can go to the server and back, and they still have their functions when they arrive:

```naga
class Order {
    let thing
    let amount = 1
    let price = 0

    func total() { return self.amount * self.price }
}

func backend() {
    saved let orders = []

    func buy(thing: str, amount: num) {
        let order = Order(thing, amount, 3)
        push(orders, order)
        return order
    }
}

func frontend() {
    let order = buy("Tea", 4)
    show("That's " + str(order.total()))
    live { show(str(len(orders)) + " orders so far") }
}
```

- What arrives is a copy.
- A `saved let` can hold objects too, and they're still there tomorrow.
- A class for both sides can only use its own values and other classes for both sides. If it needs files or Python, put it in `func backend()`. If it needs the page, put it in `func frontend()`.
- Visitors can change what they send. So make the object in the backend, like `buy` does, or check every value.

## Objects that draw themselves

Give a class in the frontend a function called `draw`, and `show` the object. Whenever one of its variables changes, it's drawn again:

```naga
func frontend() {
    class Counter {
        let count = 0

        func draw() {
            show("Clicked " + str(self.count) + " times")
            button("Click", self.more)
        }

        func more() { self.count += 1 }
    }

    show(Counter())
    show(Counter())
}
```

These are two counters, and each one counts for itself. Many changes right after each other are drawn once, and only the objects that changed are drawn. Text that someone is typing stays where it is.

`draw` can't change its own object or call the backend, because it runs again and again.

Changes inside a list or a dictionary count too: `self.items.append(x)`, `self.items[0] = x` and `self.items.sort()` all draw it again.

Next: [build an app from ready-made objects](ui.md), like windows, tables and charts.
