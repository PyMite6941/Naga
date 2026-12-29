// The codes of mistakes, and what naga explain says about them
package main

import "strings"

type explanation struct {
	code, title, text string
	wrong, right      string
	patterns          []string // a message with one of these in it has this code. The first one that fits wins
}

func explanationOf(e *NagaError) *explanation {
	message := e.message
	if e.inner != nil {
		return nil // the one inside has a code
	}
	for i := range explanations {
		for _, pattern := range explanations[i].patterns {
			if strings.Contains(message, pattern) {
				return &explanations[i]
			}
		}
	}
	return nil
}

var explanations = []explanation{
	// 1: how things are written
	{"N101", "a word or symbol from another language",
		"Naga has JavaScript's braces, but Python's words: and, or, not, ==, null, true, func.\nnaga fix changes most of these by itself.",
		"let ready = true\nif ready === true && !false {\n    print(\"go\")\n}", "let ready = true\nif ready == true and not false {\n    print(\"go\")\n}",
		[]string{"' instead of '", "is not part of Naga", "' instead of '==='", "use '+= 1'", " instead of '", "use 'not'", "comments start with #", "has no semicolons", "Naga has no '?'", "doesn't exist in Naga. Use"}},
	{"N102", "something is never closed",
		"Every {, \", <tag> and <!-- needs its other half. Naga points at the one that was opened.\nThe missing half usually belongs a bit further down, where the lines stop being lined up.",
		"func backend() {\n    if 1 < 2 {\n        print(\"yes\")\n}", "func backend() {\n    if 1 < 2 {\n        print(\"yes\")\n    }\n}",
		[]string{"is never closed", "is still open", "first, with \\["}},
	{"N103", "something else was expected here",
		"Naga read the line up to the marked spot, and what comes there doesn't fit. A symbol or a word before it is probably missing.",
		"let price 5\nprint(price)", "let price = 5\nprint(price)",
		[]string{"expected ", "blocks go inside { }", "start a new line", "Start a new line", "say how many seconds", "is a Naga word, so it can't be"}},
	{"N104", "text with something in it that Naga can't read",
		"In text, \\ starts something special: \\n is a new line, \\\" is a quote, \\\\ is a \\ and \\[red] is a colour.\nInside { } goes a value, and {{ is a real {.",
		`print("a \q b")`, `print("a \\q b")`,
		[]string{"character that Naga can't read", "\\\\", "after a \\", "\\[red]", "no colour called", "like \\", "{{"}},
	{"N105", "a number that doesn't work",
		"A name can't start with a digit. Very big numbers aren't exact in JavaScript, so Naga doesn't let them in.",
		"let 2nd = 5\nprint(2nd)", "let second = 5\nprint(second)",
		[]string{"can't start with a digit", "number is too long", "lose accuracy"}},
	{"N106", "too much in one place",
		"This is so long or so deep that nobody could read it either. Split it up.",
		"print(" + strings.Repeat("(", 300) + "1" + strings.Repeat(")", 300) + ")", "let one = 1\nprint(one)",
		[]string{"inside each other", "nested too deeply", "expression is too long"}},
	{"N107", "this can't get a new value",
		"Before an = goes a variable, something in a list or dictionary, or something in an object.",
		"let a = 1\na + 1 = 2", "let a = 1\na = 2\nprint(a)",
		[]string{"can go before '", "so it can't be changed", "put the function call in a variable first"}},
	{"N108", "a dictionary that can't be read",
		"The keys of a dictionary are text, so they need quotes. Without quotes, a key is a variable: {name: 1} uses the text in name.\n" +
			"Each key can only be there once. Without any ':', the { } makes a set, like {1, 2}.",
		"print({name: \"Ana\"})", "print({\"name\": \"Ana\"})",
		[]string{"dictionary keys need quotes", "in this dictionary twice", "dictionary keys are always text", "as the key. For a key called", "A dictionary has one for every key", "for a set, make a list"}},
	{"N109", "a loop, comparison or type that Naga doesn't have",
		"Naga keeps to one way of doing each thing, so programs are easy to read.",
		"let a = 5\nif 1 < a < 9 {\n    print(a)\n}", "let a = 5\nif 1 < a and a < 9 {\n    print(a)\n}",
		[]string{"can't be chained", "can only have one 'for'", "isn't a type"}},
	{"N110", "a format that Naga can't read",
		"In text, {value:format} says how a value looks: {price:.2f} has 2 digits after the point, {big:,} is 1,000,000,\n{part:.0%} is 25%, and {name:>10} fills up to 10 characters. The marked part isn't one of those.",
		"let price = 5\nprint(f\"{price:.2}\")", "let price = 5\nprint(f\"{price:.2f}\")",
		[]string{"isn't a format", "put an f at the end", "a format can have 15 digits", "fills up a number to a width"}},
	{"N111", "a match that can't be read",
		"match compares one value with each case, from the top. The first one that is the same runs, and else is for everything that's left.",
		"let day = 6\nmatch day {\n    print(day)\n}", "let day = 6\nmatch day {\n    case 6, 7 { print(\"weekend\") }\n    else { print(\"work\") }\n}",
		[]string{"a match only has", "a match needs", "the last one in a match", "instead of 'case _'"}},
	{"N112", "a small func that can't be read",
		"x => x * 2 is a func without a name. After => comes one value. For more than that, write a normal func and use its name.",
		"let double = x => { x * 2 }\nprint(double(2))", "let double = x => x * 2\nprint(double(2))",
		[]string{"only one value fits after =>"}},
	// 2: names
	{"N201", "a name that doesn't exist here",
		"The name is misspelled, or it was made somewhere that this line can't reach. A let inside { } only exists inside those { }.",
		"let name = \"Ana\"\nprint(nmae)", "let name = \"Ana\"\nprint(name)",
		[]string{"doesn't exist here"}},
	{"N202", "the same name twice",
		"Two things can't have the same name in one place. To give a variable a new value, leave out the let.",
		"let count = 1\nlet count = 2\nprint(count)", "let count = 1\ncount = 2\nprint(count)",
		[]string{"was already created", "already has a func", "Once is enough", "already has '", "is in this tag twice"}},
	{"N203", "a name that means something else",
		"Naga, Python or JavaScript already uses this name.",
		"let len = 5\nprint(len)", "let size = 5\nprint(size)",
		[]string{"is a built-in function. Pick", "means something else", "is a python word", "it's a Python word"}},
	{"N204", "something that has to be used in another way",
		"A built-in function can only be called, a class makes objects, and a library holds functions.",
		"let p = print\np(1)", "print(1)",
		[]string{"can only be called", "so make an object with it", "is a library. Use something from it", "gives its values one at a time"}},
	{"N205", "a library or an object doesn't have that",
		"The message lists what it does have.",
		"import naga files\nprint(files.raed(\"a.txt\"))", "import naga files\nprint(files.read(\"a.txt\"))",
		[]string{"' doesn't have '"}},
	// 3: the frontend and the backend
	{"N301", "a program needs func frontend() and func backend()",
		"func frontend() { } holds everything that runs on the page, and func backend() { } everything that runs on the server.\n" +
			"A program with both a page and a server part needs both. A program with only a page, or only for the terminal, needs one.",
		"server func now() {\n    return 5\n}\nshow(now())", "func backend() {\n    func now() {\n        return 5\n    }\n}\nfunc frontend() {\n    show(now())\n}",
		[]string{"so it needs func", "never starts anything", "doesn't start in main", "so other code goes inside it too", "Naga can't tell where", "put it in func frontend() or func backend().", "can't have parameters, because nothing calls it"}},
	{"N302", "this belongs in the other part",
		"The page runs on the visitor's computer, and the server on yours. So show and button only work in the frontend, and files, passwords and Python only in the backend.",
		"func backend() {\n    show(\"hi\")\n}", "func frontend() {\n    show(\"hi\")\n}",
		[]string{"' doesn't work in the ", "doesn't work in a class for both", "belongs to the backend. Move", "only works in the frontend", "only works in the backend", "only the frontend can use it", "can't be used from the page", "packages only work in the"}},
	{"N303", "one part can't reach something in the other",
		"The frontend can call any func in the backend, and gets back what it returns. Nothing else goes from one to the other:\nvariables, classes and packages stay where they are. A live let is the exception: the page always sees its newest value.",
		"func backend() {\n    let price = 5\n    func double() {\n        return price * 2\n    }\n}\nfunc frontend() {\n    show(price, double())\n}",
		"func backend() {\n    let price = 5\n    func double() {\n        return price * 2\n    }\n    func get_price() {\n        return price\n    }\n}\nfunc frontend() {\n    show(get_price(), double())\n}",
		[]string{"' belongs to ", "is in the frontend, so", "is in the backend, so", "import, so the", "so only the backend can change it", "a client let can't", "a class for both sides can't use"}},
	{"N304", "something in the wrong place",
		"funcs go directly in func frontend() or func backend(). frontend and backend themselves are outside everything, and nothing calls them.",
		"func backend() {\n    if true {\n        func hi() {\n            print(1)\n        }\n    }\n}", "func backend() {\n    func hi() {\n        print(1)\n    }\n    if true {\n        hi()\n    }\n}",
		[]string{"a func can't be in here", "an import can't be in here", "where a program starts", "runs by itself when", "already runs in", "can't start anything"}},
	{"N305", "a page needs its own address",
		"func frontend() { } is the first page, at /. Every other page says its address: func frontend(\"/about\") { }.\nOne page has one address, and one address has one page.",
		"func frontend() {\n    show(\"Shop\")\n}\nfunc frontend(\"about/\") {\n    show(\"About\")\n}", "func frontend() {\n    show(\"Shop\")\n    show(<a href=\"/about\">About</a>)\n}\nfunc frontend(\"/about\") {\n    show(\"About\")\n}",
		[]string{"One address is one page", "address of a page", "end of an address", "write an address in small letters", "an address can only have", "Pick another address", "has no first page", "page with its own address"}},
	{"N306", "a variable of a visitor, but nobody is visiting",
		"Every visitor has their own value of a private let. So only a func that the page calls can use it, because then it's clear whose it is.\nfunc backend() itself and every run without a visitor.",
		"func backend() {\n    private let clicks = 0\n    clicks = 5\n}\nfunc frontend() {\n    show(\"hi\")\n}",
		"func backend() {\n    private let clicks = 0\n    func click() {\n        clicks += 1\n        return clicks\n    }\n}\nfunc frontend() {\n    show(click())\n}",
		[]string{"nobody is visiting", "it has no visitors", "is only for the backend", "forgotten when its visitor"}},
	{"N307", "a test that can't be read",
		"A test has a name in quotes, and says with assert what should be true. naga test runs it.\nIt runs without a page, so it goes in func backend() or outside both.",
		"func frontend() {\n    test \"adds\" {\n        assert 1 + 1 == 2\n    }\n}", "func backend() {\n    func add(a, b) {\n        return a + b\n    }\n}\ntest \"adds\" {\n    assert add(1, 1) == 2\n}",
		[]string{"a test runs without a page", "say what this tests"}},
	// 4: calls and loops
	{"N401", "the wrong number of values",
		"A func needs a value for every name between its ( ), apart from the ones that have a value after an =, like func greet(name, word=\"Hi\").\n" +
			"A value can also say which one it's for: greet(word=\"Yo\", name=\"Ana\").",
		"func add(a, b) {\n    return a + b\n}\nprint(add(1))", "func add(a, b) {\n    return a + b\n}\nprint(add(1, 2))",
		[]string{", but got ", "but this button gives it", "without a name have to come", "needs a value for '", "already has a value, because", "=' can't be used here, because", "needs a value after = too", "with key= needs one list", "key= or reverse= is there twice", "nothing gives this func"}},
	{"N402", "return, yield, break or continue in the wrong place",
		"break and continue need a loop around them, and return and yield need a func.",
		"let a = 1\nif a == 1 {\n    break\n}", "for a in range(3) {\n    if a == 1 {\n        break\n    }\n}",
		[]string{"only works inside a loop", "only works inside a function", "with yield can't return", "can't use yield", "return can't be used inside", "can't be used in finally", "can't leave a finally block", "yield doesn't work in a class"}},
	{"N403", "a live block that can't work",
		"Everything in a live block runs again each time a live let changes. So it only shows things, and doesn't call the backend.",
		"func backend() {\n    live let total = 0\n    func more() {\n        total += 1\n    }\n}\nfunc frontend() {\n    live {\n        show(total, more())\n    }\n}",
		"func backend() {\n    live let total = 0\n    func more() {\n        total += 1\n    }\n}\nfunc frontend() {\n    more()\n    live {\n        show(total)\n    }\n}",
		[]string{"a live block can't", "draw doesn't need", "draw can't"}},
	// 5: classes
	{"N501", "a class that doesn't fit together",
		"A class has its lets at the top, then its funcs. init runs when an object is made, and super.name() is the func of the class that it extends.",
		"class Dog extends Animal {\n    let name\n}\nprint(Dog(\"Rex\").name)", "class Animal {\n    let name\n}\nclass Dog extends Animal {\n    let age = 0\n}\nprint(Dog(\"Rex\").name)",
		[]string{"isn't a class", "extending itself", "doesn't extend a class", "a class only has", "use 'init'", "super only works", "like the one in"}},
	// 6: tags
	{"N601", "a tag that isn't right",
		"Tags look like HTML: <name attribute=\"text\" other={value}>inside</name>. They only work in the frontend.",
		"func frontend() {\n    <button onclick=\"go\">Go</button>\n}", "func frontend() {\n    func go() {\n        show(\"going\")\n    }\n    <button onclick={go}>Go</button>\n}",
		[]string{"doesn't fit inside <", "in this tag", "in a tag", "of a tag", "can't have anything inside it", ", like this: <", "={", "=' ", "<script>", "&lt;", "srcdoc", "a tag makes"}},
	// 7: imports
	{"N701", "an import that can't work",
		"import naga files is one of Naga's own libraries, or one in naga_env/libraries. import \"shapes.naga\" as shapes is a file of yours,\n" +
			"and its path starts at the folder of the file that the import is in. Packages are import python name and import js \"name\" as name.",
		"import naga flies\nprint(flies.read(\"a.txt\"))", "import naga files\nprint(files.read(\"a.txt\"))",
		[]string{"there is no library", "after import", "is a file of yours", "a file of yours is imported", "write / between folders", "in the program's folder", "The path starts at the folder", "only .naga files are imported", "it can't be opened", "write it like this: import \"", "say where '", "write it like this: import js", "add a short name", "npm package", "importing itself", "library name", "a library can't use", "saved as UTF-8", "not in a library", "shell has no page"}},
	{"N702", "something that a private program can't do",
		"private at the top of a program promises that nothing leaves this computer. So everything that could reach another one is refused.",
		"private\nimport python math\nprint(math.sqrt(4))", "private\nimport naga files\nfiles.write(\"a.txt\", \"only here\")",
		[]string{"a private program can't"}},
}
