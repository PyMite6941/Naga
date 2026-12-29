const _num = x => typeof x === "number";
const _text = x => typeof x === "string";

function _dict(x) {
    if (typeof x !== "object" || x === null) return false;
    const parent = Object.getPrototypeOf(x);
    return parent === null || parent === Object.prototype;
}

// Things from npm packages (dates, page elements...) follow their own rules
const _foreign = x => (typeof x === "object" || typeof x === "function") && x !== null && !Array.isArray(x) && !_dict(x) && !_own(x) && !_is_set(x);
const _is_set = x => x instanceof Set;

// What every class in a Naga program extends
class _Object {
    static _fields = [];
    static _side = "both";
    static _inputs = {};
    static async _fill() {}
}
const _own = x => x instanceof _Object;
const _classes = {}; // only the ones whose objects can cross the network
// inputs has what each method takes: how many values it needs at least, and their names
function _class(made, name, side, fields, inputs = {}) {
    made._name = name;
    made._side = side;
    made._fields = [...made._fields, ...fields];
    made._inputs = { ...made._inputs, ...inputs };
    if (side === "both") _classes[name] = made;
}
async function _new(made, values) {
    const x = new made();
    if (typeof made.prototype.init === "function") {
        await made._fill(x, {});
        await x.init(...values);
    } else {
        await made._fill(x, Object.fromEntries(values.map((value, i) => [made._fields[i], value]).filter(pair => pair[1] !== undefined)));
    }
    return x;
}
const _amount = (least, most, thing) => (least === most ? `${least} ${thing}${least === 1 ? "" : "s"}` : `${least} to ${most} ${thing}s`);
function _count(name, given, least, most = least) {
    if (given.length < least || given.length > most) throw new Error(`'${name}' needs ${_amount(least, most, "argument")}`);
}
const _called = run => (run._word === undefined ? "this func" : `'${run._word}'`);
// x => x * 2. A browser often gives a func more than it asked for, so those are left out
function _small(amount, run) {
    const checked = async (...given) => {
        if (given.length < amount) throw new Error(`this func needs ${_amount(amount, amount, "argument")}`);
        return run(...given.slice(0, amount));
    };
    return Object.assign(checked, { _least: amount, _most: amount });
}
// dog.say(word="hi")
function _run_named(box, name, given, named) {
    const listed = _own(box) && (box.constructor._inputs[name] ?? (typeof box.constructor.prototype[name] === "function" ? [0] : null));
    if (listed) return _run(box, name, _arrange(name, listed.slice(1), listed[0], given, named));
    if (!Array.isArray(box) || name !== "sort") throw new Error("values with a name only work for your own funcs, and functions from Python packages");
    for (const word of Object.keys(named)) if (word !== "key" && word !== "reverse") throw new Error(`'sort' doesn't have '${word}'. It has key and reverse.`);
    if (given.length > 0) throw new Error("'sort' needs 0 arguments");
    _changeable(box);
    return _sorted_by(box, named.key ?? null, named.reverse ?? false).then(sorted => {
        box.splice(0, box.length, ...sorted);
        _touch();
        return null;
    });
}
function _arrange(word, names, least, given, named) {
    const result = [...given];
    let last = -1;
    for (const name of Object.keys(named)) {
        const i = names.indexOf(name);
        if (i < 0) throw new Error(`'${word}' doesn't have '${name}'. It has ${names.join(", ") || "no values"}.`);
        if (i < given.length) throw new Error(`'${name}' already has a value, because the values without a name are used first.`);
        last = Math.max(last, i);
    }
    for (let i = given.length; i <= last; i++) {
        if (!Object.hasOwn(named, names[i]) && i < least) throw new Error(`'${word}' needs a value for '${names[i]}' too.`);
        result.push(named[names[i]]);
    }
    return result;
}
// A method taken from its object still has to know which object it's for
const _taken = new WeakMap();
function _method(x, name) {
    if (!_taken.has(x)) _taken.set(x, {});
    const known = _taken.get(x);
    if (!Object.hasOwn(known, name)) known[name] = Object.assign(x[name].bind(x), { _least: x.constructor._inputs[name]?.[0] ?? 0, _most: x[name].length, _word: name });
    return known[name];
}
// Private programs check with this that something is their own object, and not a part of the browser
function _mine(x) {
    if (!_own(x)) throw new Error("a private program can only use this on its own objects");
    return x;
}

// What counts as true follows Python: empty lists and dictionaries are false
function _true(x) {
    if (Array.isArray(x)) return x.length > 0;
    if (_dict(x)) return Object.keys(x).length > 0;
    if (_is_set(x)) return x.size > 0;
    return Number.isNaN(x) || Boolean(x);
}
function _add(a, b) {
    if ((_num(a) && _num(b)) || (_text(a) && _text(b))) return a + b;
    if (Array.isArray(a) && Array.isArray(b)) return [...a, ...b];
    if (_text(a) || _text(b)) throw new Error("+ can't join text and something else. Use str(x) first");
    throw new Error("+ needs two numbers, two strings or two lists");
}
function _grow(a, b) {
    if (!(Array.isArray(a) && Array.isArray(b))) return _add(a, b);
    _changeable(a);
    for (const item of [...b]) a.push(item);
    _touch();
    return a;
}
function _numbers(a, b, symbol) {
    if (!(_num(a) && _num(b))) throw new Error(symbol + " needs two numbers");
}
function _sub(a, b) {
    _numbers(a, b, "-");
    return a - b;
}
function _mul(a, b) {
    if (_num(a) && _num(b)) return a * b;
    if (_text(b) || Array.isArray(b)) [a, b] = [b, a];
    if (Number.isInteger(b) && _text(a)) return a.repeat(Math.max(b, 0));
    if (Number.isInteger(b) && Array.isArray(a)) return Array.from({ length: Math.max(b, 0) }, () => a).flat(1);
    throw new Error("* needs two numbers, or text or a list and a whole number");
}
function _div(a, b) {
    _numbers(a, b, "/");
    if (b === 0) throw new Error("division by zero");
    return a / b;
}
function _mod(a, b) {
    _numbers(a, b, "%");
    if (b === 0) throw new Error("division by zero");
    // Python's answer has the same sign as b. JavaScript's has the same sign as a
    const left = a % b;
    return left !== 0 && left < 0 !== b < 0 ? left + b : left;
}
function _floor(a, b) {
    _numbers(a, b, "//");
    if (b === 0) throw new Error("division by zero");
    const exact = (a - _mod(a, b)) / b, floor = Math.floor(exact);
    return exact - floor > 0.5 ? floor + 1 : floor;
}
function _pow(a, b) {
    _numbers(a, b, "**");
    if (a === 0 && b < 0) throw new Error("division by zero");
    let result = 1;
    if (Number.isInteger(b)) {
        // Always in the same order, so Python gets exactly the same answer
        let base = a;
        for (let left = Math.abs(b); left > 0; left = Math.floor(left / 2)) {
            if (left % 2 === 1) result *= base;
            if (left > 1) base *= base;
        }
        if (b < 0) result = 1 / result;
    } else if (a < 0) {
        throw new Error("a number below 0 can only have a whole number after **");
    } else {
        result = b === 0.5 ? Math.sqrt(a) : a ** b;
    }
    if (!Number.isFinite(result)) throw new Error("this number is too big");
    return result;
}
function _neg(a) {
    if (!_num(a)) throw new Error("- needs a number");
    return -a;
}

// Below 0, 0 or above 0. Text is compared by whole characters, like Python does
function _order(a, b) {
    if (_num(a) && _num(b)) return a - b;
    if (!(_text(a) && _text(b))) throw new Error("< and > need two numbers or two strings");
    const x = Array.from(a), y = Array.from(b);
    for (let i = 0; i < x.length && i < y.length; i++) {
        if (x[i] !== y[i]) return x[i].codePointAt(0) - y[i].codePointAt(0);
    }
    return x.length - y.length;
}
function _compare(a, b, test) {
    // Subtracting two infinities gives NaN, so numbers are compared directly
    return _num(a) && _num(b) ? test(a, b) : test(_order(a, b), 0);
}
const _less = (a, b) => _compare(a, b, (x, y) => x < y);
const _more = (a, b) => _compare(a, b, (x, y) => x > y);
const _less_eq = (a, b) => _compare(a, b, (x, y) => x <= y);
const _more_eq = (a, b) => _compare(a, b, (x, y) => x >= y);

function _eq(a, b) {
    a = a ?? null;
    b = b ?? null;
    if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => _eq(x, b[i]));
    if (_dict(a) && _dict(b)) {
        const keys = Object.keys(a);
        return keys.length === Object.keys(b).length && keys.every(key => Object.hasOwn(b, key) && _eq(a[key], b[key]));
    }
    if (_is_set(a) && _is_set(b)) return a.size === b.size && [...a].every(x => b.has(x));
    return a === b;
}

function _place(length, key) {
    if (Number.isInteger(key) && key >= -length && key < length) return key < 0 ? key + length : key;
    throw new Error("index out of range");
}
function _get(box, key) {
    if (Array.isArray(box)) return box[_place(box.length, key)];
    if (_text(box)) {
        const characters = Array.from(box);
        return characters[_place(characters.length, key)];
    }
    if (_dict(box)) {
        if (!_text(key)) throw new Error("dictionary keys must be strings");
        if (Object.hasOwn(box, key)) return box[key];
        throw new Error("key not found: " + key);
    }
    if (_foreign(box)) return box[key];
    throw new Error("[ ] needs a list, a string or a dictionary");
}
function _slice(box, start, stop) {
    if (![start, stop].every(x => x === null || Number.isInteger(x))) throw new Error("[ : ] needs whole numbers");
    if (_text(box)) return Array.from(box).slice(start ?? 0, stop ?? undefined).join("");
    if (_dict(box) || _own(box) || typeof box?.slice !== "function") throw new Error("[ : ] needs a list or a string");
    return box.slice(start ?? 0, stop ?? undefined);
}
function _has(x, box) {
    if (Array.isArray(box)) return box.some(item => _eq(x, item));
    if (_text(box)) {
        if (_text(x)) return box.includes(x);
        throw new Error("only text can be in a string");
    }
    if (_dict(box)) return _text(x) && Object.hasOwn(box, x);
    if (_is_set(box)) return box.has(x);
    if (_foreign(box) && typeof box.has === "function") return box.has(x);
    throw new Error("in needs a list, a string or a dictionary");
}
// The page only has a copy of a live variable, so changing it there would do nothing for anyone else
function _changeable(box) {
    if (Object.isFrozen(box)) throw new Error("only the backend can change a live let");
}
function _set(box, key, value) {
    if (Array.isArray(box) || _dict(box)) _changeable(box);
    if (Array.isArray(box)) {
        box[_place(box.length, key)] = value;
    } else if (_dict(box)) {
        if (!_text(key)) throw new Error("dictionary keys must be strings");
        // Plain box[key] = value would do something else for the key "__proto__"
        Object.defineProperty(box, key, { value, writable: true, enumerable: true, configurable: true });
    } else if (_foreign(box)) {
        box[key] = value;
    } else {
        throw new Error("only a list or a dictionary can be changed with [ ]");
    }
    _touch();
}
function _attr(box, name) {
    if (_own(box) && !Object.hasOwn(box, name) && box.constructor.prototype[name] !== undefined) return _method(box, name);
    const own = _dict(box) && Object.hasOwn(box, name) ? null : _method_for(box, name);
    if (own !== null) return (...given) => _run(box, name, given);
    const value = box?.[name];
    if (value === undefined) throw new Error("." + name + " doesn't exist here");
    return value;
}
function _set_attr(box, name, value) {
    if (_dict(box)) throw new Error('use ["' + name + '"] to change a dictionary');
    if (_own(box)) {
        if (!Object.hasOwn(box, name)) throw new Error("." + name + (name in box ? " can't be changed here" : " doesn't exist here"));
        _changeable(box);
        _changing(box);
        box[name] = value;
        _touch();
        return;
    }
    if (!_foreign(box)) throw new Error("." + name + " can't be changed here");
    box[name] = value;
}

function _iter(x) {
    if (_dict(x)) return Object.keys(x);
    if (_is_set(x)) return [...x]; // so it can change in the loop
    if (x?.[Symbol.iterator]) return x;
    throw new Error("for needs a list, a string or a dictionary");
}
function* _steps(start, stop, step = 1) {
    if (stop === undefined) [start, stop] = [0, start];
    if (![start, stop, step].every(Number.isInteger)) throw new Error("range needs whole numbers");
    if (step === 0) throw new Error("range can't move in steps of 0");
    for (let i = start; step > 0 ? i < stop : i > stop; i += step) yield i;
}
const _range = (...numbers) => [..._steps(...numbers)];

function _len(x) {
    if (_text(x)) return Array.from(x).length;
    if (_dict(x)) return Object.keys(x).length;
    if (Array.isArray(x) || _foreign(x) && typeof x.length === "number") return x.length;
    if ((_is_set(x) || _foreign(x)) && typeof x.size === "number") return x.size;
    throw new Error("len needs a list, a string or a dictionary");
}
function _push(box, x) {
    if (!Array.isArray(box)) throw new Error("push needs a list");
    _changeable(box);
    box.push(x);
    _touch();
    return null;
}

function _parts(x, amount) {
    if (!_text(x) && !x?.[Symbol.iterator] && !_dict(x)) throw new Error(`only a list can be split into ${amount} names`);
    const parts = [..._iter(x)];
    if (parts.length !== amount) throw new Error(`there are ${amount} names, but ${parts.length} value${parts.length === 1 ? "" : "s"}`);
    return parts;
}
const _apart = (x, amount) => Array.from(_iter(x), item => _parts(item, amount));
// [value for x in items if test]. work gives the value in a list, or null to leave it out
async function _gather(items, work) {
    const result = [];
    for (const item of items) {
        const found = await work(item);
        if (found !== null) result.push(found[0]);
    }
    return result;
}

// The other built-in functions
function _best(word, given, better) {
    if (given.length === 1) {
        if (!_text(given[0]) && !given[0]?.[Symbol.iterator] && !_dict(given[0])) throw new Error(word + " needs a list, or more than one value");
        given = [..._iter(given[0])];
    }
    if (given.length === 0) throw new Error(word + " needs at least one value");
    return given.reduce((best, x) => (better(x, best) ? x : best));
}
const _max = (...given) => _best("max", given, (x, best) => _before(best, x));
const _min = (...given) => _best("min", given, _before);
function _sum(x) {
    let total = 0;
    for (const item of _iter(x)) {
        if (!_num(item)) throw new Error("sum needs a list of numbers");
        total += item;
    }
    return total;
}
function _abs(x) {
    if (!_num(x)) throw new Error("abs needs a number");
    return Math.abs(x);
}
function _round(x, digits = 0) {
    if (!Number.isInteger(digits) || digits < -15 || digits > 15) throw new Error("round needs a whole number from -15 to 15 for the digits");
    if (!_num(x)) throw new Error("round needs a number");
    if (digits < 0 && Number.isFinite(x)) {
        const step = 10 ** -digits, rest = Math.abs(x) % step, below = Math.abs(x) - rest;
        const up = rest > step / 2 || (rest === step / 2 && (below / step) % 2 === 1);
        const near = up ? below + step : below;
        return x < 0 ? 0 - near : near;
    }
    if (!(Math.abs(x) < 2 ** 52)) return x;
    // Exactly in the middle goes to the even one, like in Python. toFixed takes the one further from 0
    const near = Math.abs(x).toFixed(digits), all = Math.abs(x).toFixed(digits + 60);
    const middle = /^50*$/.test(all.slice(all.length - 60)), odd = Number(near.at(-1)) % 2 === 1;
    const result = middle && odd ? Number(all.slice(0, all.length - 60)) : Number(near);
    return x < 0 ? 0 - result : result;
}
// Like <, but lists work too: the first items that differ decide
function _before(a, b) {
    if (!Array.isArray(a) || !Array.isArray(b)) return _less(a, b);
    for (let i = 0; i < a.length && i < b.length; i++) if (!_eq(a[i], b[i])) return _before(a[i], b[i]);
    return a.length < b.length;
}
const _in_order = (a, b) => (_before(a, b) ? -1 : _before(b, a) ? 1 : 0);
const _sorted = x => [..._iter(x)].sort(_in_order);
// sorted, max and min with key=. The func can be one that waits for the backend, so these wait too
async function _with_keys(x, key) {
    const items = [..._iter(x)], result = [];
    if (key !== null && typeof key !== "function") throw new Error("key needs a func");
    for (const item of items) result.push([key === null ? item : await key(item), item]);
    return result;
}
async function _sorted_by(x, key, reverse) {
    const pairs = await _with_keys(x, key), sign = _true(reverse) ? -1 : 1;
    return pairs.sort((a, b) => sign * _in_order(a[0], b[0])).map(pair => pair[1]);
}
async function _best_by(word, x, key, better) {
    if (!_text(x) && !x?.[Symbol.iterator] && !_dict(x)) throw new Error(word + " needs a list, or more than one value");
    const pairs = await _with_keys(x, key);
    if (pairs.length === 0) throw new Error(word + " needs at least one value");
    return pairs.reduce((best, pair) => (better(pair[0], best[0]) ? pair : best))[1];
}
const _max_by = (x, key) => _best_by("max", x, key, (x, best) => _before(best, x));
const _min_by = (x, key) => _best_by("min", x, key, _before);
const _reversed = x => [..._iter(x)].reverse();
function _enumerate(x, start = 0) {
    if (!Number.isInteger(start)) throw new Error("enumerate needs a whole number to start at");
    return Array.from(_iter(x), (item, i) => [start + i, item]);
}
function _zip(...lists) {
    const all = lists.map(x => [..._iter(x)]);
    return Array.from({ length: Math.min(...all.map(x => x.length)) }, (_, i) => all.map(x => x[i]));
}
const _list = x => [..._iter(x)];
function _in_set(x) {
    if (_num(x) || _text(x) || typeof x === "boolean" || x === null) return x;
    throw new Error("a set can only have numbers, text, true, false and null in it");
}
const _set_of = (x = []) => new Set(Array.from(_iter(x), _in_set));
function _dict_of(pairs) {
    const result = {};
    for (const [key, value] of pairs) Object.defineProperty(result, _key(key), { value, writable: true, enumerable: true, configurable: true });
    return result;
}
const _any = x => [..._iter(x)].some(_true);
const _all = x => [..._iter(x)].every(_true);
function _int(x) {
    if (_text(x)) {
        if (!/^[+-]?[0-9]+$/.test(_strip(x))) throw new Error(_inside(x) + " isn't a whole number");
        x = Number(_strip(x));
    } else if (!_num(x)) throw new Error("int needs text or a number");
    if (!Number.isFinite(x)) throw new Error("this number is too big for int");
    return Math.trunc(x) + 0;
}
function _float(x) {
    if (_text(x)) {
        if (!/^[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?$/.test(_strip(x))) throw new Error(_inside(x) + " isn't a number");
        return Number(_strip(x));
    }
    if (!_num(x)) throw new Error("float needs text or a number");
    return x;
}

// Text, lists and dictionaries have Python's functions on the page too, with the same answers. See methods.go
const _strip = (x, characters = null, left = true, right = true) => {
    const all = Array.from(x), fits = characters === null ? c => /[\s\x1c-\x1f\x85]/.test(c) : c => _wanted(characters).includes(c);
    let start = 0, stop = all.length;
    while (left && start < stop && fits(all[start])) start++;
    while (right && start < stop && fits(all[stop - 1])) stop--;
    return all.slice(start, stop).join("");
};
function _wanted(x) {
    if (!_text(x)) throw new Error("this needs text");
    return x;
}
function _whole_number(x) {
    if (!Number.isInteger(x)) throw new Error("this needs a whole number");
    return x;
}
function _separator(x) {
    if (_wanted(x) === "") throw new Error("empty separator");
    return x;
}
const _size = x => Array.from(x).length;
const _place_of = (x, i) => (i < 0 ? -1 : _size(x.slice(0, i)));
function _found(i, message) {
    if (i < 0) throw new Error(message);
    return i;
}
const _every_letter = (x, test) => x !== "" && Array.from(x).every(c => test.test(c));
function _fill(x, width, fill, left, right) {
    if (_size(_wanted(fill)) !== 1) throw new Error("the character to fill with has to be one character");
    const missing = Math.max(_whole_number(width) - _size(x), 0);
    const before = left && right ? Math.floor(missing / 2) + (missing & width & 1) : left ? missing : 0;
    return fill.repeat(before) + x + fill.repeat(missing - before);
}
function _split(x, by = null, most = -1, from_right = false) {
    _whole_number(most);
    let parts = by === null ? x.split(/[\s\x1c-\x1f\x85]+/).filter(part => part !== "") : x.split(_separator(by));
    if (most < 0 || parts.length <= most + 1) return parts;
    if (by !== null) {
        return from_right ? [parts.slice(0, parts.length - most).join(by), ...parts.slice(parts.length - most)]
            : [...parts.slice(0, most), parts.slice(most).join(by)];
    }
    // The rest stays as it was, with its own spaces
    let rest = _strip(x, null, !from_right, from_right);
    parts = [];
    while (parts.length < most) {
        const at = from_right ? rest.search(/[\s\x1c-\x1f\x85][^\s\x1c-\x1f\x85]*$/) : rest.search(/[\s\x1c-\x1f\x85]/);
        parts.push(from_right ? rest.slice(at + 1) : rest.slice(0, at));
        rest = _strip(from_right ? rest.slice(0, at) : rest.slice(at), null, !from_right, from_right);
    }
    return from_right ? [rest, ...parts.reverse()] : [...parts, rest];
}
const _text_methods = {
    lower: x => x.toLowerCase(), upper: x => x.toUpperCase(),
    title: x => x.replace(/\p{L}+/gu, word => _capital(word)),
    capitalize: x => _capital(x),
    strip: (x, c) => _strip(x, c), lstrip: (x, c) => _strip(x, c, true, false), rstrip: (x, c) => _strip(x, c, false, true),
    startswith: (x, part) => x.startsWith(_wanted(part)), endswith: (x, part) => x.endsWith(_wanted(part)),
    find: (x, part) => _place_of(x, x.indexOf(_wanted(part))), rfind: (x, part) => _place_of(x, x.lastIndexOf(_wanted(part))),
    index: (x, part) => _found(_place_of(x, x.indexOf(_wanted(part))), "substring not found"),
    rindex: (x, part) => _found(_place_of(x, x.lastIndexOf(_wanted(part))), "substring not found"),
    isdigit: x => _every_letter(x, /\p{Nd}/u), isalpha: x => _every_letter(x, /\p{L}/u), isalnum: x => _every_letter(x, /[\p{L}\p{N}]/u),
    isspace: x => _every_letter(x, /[\s\x1c-\x1f\x85]/),
    isupper: x => x.toUpperCase() === x && x.toLowerCase() !== x, islower: x => x.toLowerCase() === x && x.toUpperCase() !== x,
    center: (x, width, fill = " ") => _fill(x, width, fill, true, true),
    ljust: (x, width, fill = " ") => _fill(x, width, fill, false, true), rjust: (x, width, fill = " ") => _fill(x, width, fill, true, false),
    splitlines: x => x.replace(/\r\n?/g, "\n").replace(/\n$/, "").split("\n").slice(x === "" ? 1 : 0),
    split: (x, by, most) => _split(x, by, most), rsplit: (x, by, most) => _split(x, by, most, true),
    count: (x, part) => (_wanted(part) === "" ? _size(x) + 1 : x.split(part).length - 1),
    join: (x, items) => [..._iter(items)].map(part => {
        if (!_text(part)) throw new Error("join needs a list with only text in it");
        return part;
    }).join(x),
    replace: (x, old, by, most = -1) => {
        const parts = _wanted(old) === "" ? ["", ...Array.from(x), ""] : x.split(old);
        _wanted(by);
        const amount = _whole_number(most) < 0 ? parts.length - 1 : Math.min(most, parts.length - 1);
        return parts.slice(0, amount + 1).join(by) + parts.slice(amount + 1).map(part => old + part).join("");
    },
    removeprefix: (x, part) => (x.startsWith(_wanted(part)) ? x.slice(part.length) : x),
    removesuffix: (x, part) => (part !== "" && x.endsWith(_wanted(part)) ? x.slice(0, x.length - part.length) : x),
    partition: (x, by) => {
        const at = x.indexOf(_separator(by));
        return at < 0 ? [x, "", ""] : [x.slice(0, at), by, x.slice(at + by.length)];
    },
    rpartition: (x, by) => {
        const at = x.lastIndexOf(_separator(by));
        return at < 0 ? ["", "", x] : [x.slice(0, at), by, x.slice(at + by.length)];
    },
    zfill: (x, width) => {
        const missing = "0".repeat(Math.max(_whole_number(width) - _size(x), 0));
        return missing !== "" && /^[+-]/.test(x) ? x[0] + missing + x.slice(1) : missing + x;
    },
};
function _capital(x) {
    const [first = "", ...rest] = x;
    return first.toUpperCase() + rest.join("").toLowerCase();
}
const _place_in = (x, item) => x.findIndex(other => _eq(other, item));
const _list_methods = {
    append: (x, item) => { x.push(item); },
    extend: (x, more) => { x.push(...[..._iter(more)]); },
    insert: (x, i, item) => { x.splice(_whole_number(i), 0, item); },
    remove: (x, item) => { x.splice(_found(_place_in(x, item), "list.remove(x): x not in list"), 1); },
    pop: (x, i = -1) => {
        if (x.length === 0) throw new Error("pop from empty list");
        return x.splice(_place(x.length, i), 1)[0];
    },
    index: (x, item) => _found(_place_in(x, item), _str(item) + " is not in list"),
    count: (x, item) => x.filter(other => _eq(other, item)).length,
    sort: x => { x.sort(_in_order); },
    reverse: x => { x.reverse(); },
    copy: x => [...x],
    clear: x => { x.length = 0; },
};
function _key(x) {
    if (!_text(x)) throw new Error("dictionary keys must be strings");
    return x;
}
const _dict_methods = {
    get: (x, key, other = null) => (Object.hasOwn(x, _key(key)) ? x[key] : other),
    setdefault: (x, key, other = null) => {
        if (!Object.hasOwn(x, _key(key))) _set(x, key, other);
        return x[key];
    },
    pop: (x, key, ...other) => {
        if (Object.hasOwn(x, _key(key))) {
            const value = x[key];
            delete x[key];
            return value;
        }
        if (other.length === 0) throw new Error("key not found: " + key);
        return other[0];
    },
    keys: x => Object.keys(x), values: x => Object.values(x), items: x => Object.entries(x),
    update: (x, more) => {
        if (!_dict(more)) throw new Error("update needs a dictionary");
        for (const key of Object.keys(more)) _set(x, key, more[key]);
    },
    copy: x => Object.fromEntries(Object.entries(x)),
    clear: x => { for (const key of Object.keys(x)) delete x[key]; },
};
const _set_methods = {
    add: (x, item) => { x.add(_in_set(item)); },
    discard: (x, item) => { x.delete(item); },
    remove: (x, item) => { if (!x.delete(item)) throw new Error("set.remove(x): x not in set"); },
    union: (x, more) => _set_of([...x, ..._iter(more)]),
    intersection: (x, other) => { const both = _set_of(other); return new Set([...x].filter(item => both.has(item))); },
    difference: (x, other) => { const less = _set_of(other); return new Set([...x].filter(item => !less.has(item))); },
    issubset: (x, other) => { const all = _set_of(other); return [...x].every(item => all.has(item)); },
    issuperset: (x, other) => [..._set_of(other)].every(item => x.has(item)),
    update: (x, more) => { for (const item of _set_of(more)) x.add(item); },
    copy: x => new Set(x),
    clear: x => { x.clear(); },
};
const _changes = new Set(["add", "discard", "append", "extend", "insert", "remove", "pop", "sort", "reverse", "clear", "setdefault", "update"]);
// How many values the ones with a choice can get. The others need what they have
const _amounts = {
    strip: [0, 1], lstrip: [0, 1], rstrip: [0, 1], split: [0, 2], rsplit: [0, 2], center: [1, 2], ljust: [1, 2], rjust: [1, 2],
    replace: [2, 3], get: [1, 2], setdefault: [1, 2],
};
function _method_for(box, name) {
    const all = _text(box) ? _text_methods : Array.isArray(box) ? _list_methods : _dict(box) ? _dict_methods : _is_set(box) ? _set_methods : null;
    return all && Object.hasOwn(all, name) ? all[name] : null;
}
// JavaScript's list functions that take a func. Naga's funcs can wait for the backend, so these wait for each answer
const _lists = {
    async map(xs, f) {
        const result = [];
        for (let i = 0; i < xs.length; i++) result.push(await f(xs[i], i, xs));
        return result;
    },
    async forEach(xs, f) { await _lists.map(xs, f); return null; },
    async flatMap(xs, f) { return (await _lists.map(xs, f)).flat(); },
    async filter(xs, f) {
        const result = [];
        for (let i = 0; i < xs.length; i++) if (_true(await f(xs[i], i, xs))) result.push(xs[i]);
        return result;
    },
    async findIndex(xs, f) {
        for (let i = 0; i < xs.length; i++) if (_true(await f(xs[i], i, xs))) return i;
        return -1;
    },
    async find(xs, f) { return xs[await _lists.findIndex(xs, f)] ?? null; },
    async some(xs, f) { return await _lists.findIndex(xs, f) >= 0; },
    async every(xs, f) { return await _lists.findIndex(xs, async (...x) => !_true(await f(...x))) < 0; },
    async reduce(xs, f, ...first) {
        if (!xs.length && !first.length) throw new Error("reduce needs a first value for an empty list");
        let result = first.length ? first[0] : xs[0];
        for (let i = first.length ? 0 : 1; i < xs.length; i++) result = await f(result, xs[i], i, xs);
        return result;
    },
    async sort(xs, f) {
        const merged = async list => {
            if (list.length < 2) return list;
            const middle = list.length >> 1, a = await merged(list.slice(0, middle)), b = await merged(list.slice(middle)), result = [];
            while (a.length && b.length) result.push(await f(a[0], b[0]) <= 0 ? a.shift() : b.shift());
            return [...result, ...a, ...b];
        };
        xs.splice(0, xs.length, ...await merged([...xs]));
        _touch();
        return xs;
    },
};
function _run(box, name, given) {
    const own = _dict(box) && Object.hasOwn(box, name) && typeof box[name] === "function" ? null : _method_for(box, name);
    // Something that Python can't have, like a function that compares or a pattern, is for JavaScript's own
    if (own === null || !_dict(box) && given.some(_foreign) && typeof box[name] === "function") {
        if (typeof box?.[name] !== "function") throw new Error(`.${name} doesn't exist here`);
        if (Array.isArray(box) && Object.hasOwn(_lists, name) && typeof given[0] === "function") {
            if (name === "sort") _changeable(box);
            const [run, ...more] = given;
            // The second value is its place in the list. That shouldn't end up in something with a value of its own
            const amount = run._least === run._most ? run._most : Math.max(run._least, 1);
            return _lists[name](box, amount === undefined ? run : (...values) => run(...values.slice(0, name === "reduce" ? run._most : amount)), ...more);
        }
        const answer = box[name](...given);
        if (Array.isArray(box)) _touch();
        return answer;
    }
    const [least, most] = name === "pop" ? (_dict(box) ? [1, 2] : [0, 1]) : _amounts[name] ?? [own.length - 1, own.length - 1];
    if (given.length < least || given.length > most) throw new Error(`this needs ${least} argument${least === 1 ? "" : "s"}`);
    if (_changes.has(name)) {
        _changeable(box);
        _touch();
    }
    return own(box, ...given) ?? null;
}

const _str = x => (_text(x) ? x : _inside(x));
// An object inside another one is only its name, because objects often know each other
function _inside(x, short = false) {
    if (_text(x)) return JSON.stringify(x);
    if (Array.isArray(x)) return "[" + x.map(item => _inside(item, short)).join(", ") + "]";
    if (_dict(x)) return "{" + Object.keys(x).map(key => JSON.stringify(key) + ": " + _inside(x[key], short)).join(", ") + "}";
    if (_is_set(x)) return x.size === 0 ? "set()" : "{" + [...x].map(item => _inside(item)).join(", ") + "}";
    if (_own(x)) return x.constructor._name + (short ? "" : " " + _inside({ ...x }, true));
    return String(x ?? null);
}

// Objects cross the network as a dictionary with the name of their class in it
const _MARK = "naga class", _SET_MARK = "naga set";
async function _receive(x) {
    if (Array.isArray(x)) {
        for (let i = 0; i < x.length; i++) x[i] = await _receive(x[i]);
    } else if (_dict(x)) {
        for (const key of Object.keys(x)) if (typeof x[key] === "object") _set(x, key, await _receive(x[key]));
        if (Array.isArray(x[_SET_MARK]) && Object.keys(x).length === 1) return _set_of(x[_SET_MARK]);
        const made = _text(x[_MARK]) && Object.hasOwn(_classes, x[_MARK]) && _classes[x[_MARK]];
        if (made) {
            const result = new made();
            await made._fill(result, x);
            return result;
        }
    }
    return x;
}

// Only simple values can cross the network. JSON would quietly drop or change the rest
function _sendable(x) {
    if (x === null || _text(x) || typeof x === "boolean" || (_num(x) && Number.isFinite(x))) return x;
    if (Array.isArray(x)) return x.map(_sendable);
    if (_dict(x)) {
        return Object.fromEntries(Object.keys(x).map(key => [key, _sendable(x[key])]));
    }
    if (_is_set(x)) return { [_SET_MARK]: [...x].map(_sendable) };
    if (_own(x)) {
        const { _name, _side, _fields } = x.constructor;
        if (_side === "both") return { [_MARK]: _name, ...Object.fromEntries(_fields.map(field => [field, _sendable(x[field])])) };
        throw new Error(`'${_name}' belongs to the ${_side === "client" ? "frontend" : "backend"}, so its objects can't be sent. A class outside func frontend() and func backend() works on both sides.`);
    }
    throw new Error("only numbers, strings, true/false, null, lists and dictionaries can be sent to the server");
}

function _fail(x) {
    throw new Error(_str(x));
}
const _message = error => String(error?.message || error);
const _kind = x =>
    _num(x) ? "num" : _text(x) ? "str" : typeof x === "boolean" ? "bool" : Array.isArray(x) ? "list"
        : _dict(x) ? "dict" : _is_set(x) ? "set" : _own(x) ? x.constructor._name : x === null || x === undefined ? "null" : "something else";
function _need_type(x, kind, name) {
    const found = _kind(x);
    if (found !== kind) throw new Error(`'${name}' has to be a ${kind}, but it got ${found}`);
}

// f"{x:.2f}". The compiler already made sure that the format is right
const _FORMAT = /^(?:([^{}])?([<>^]))?(\+)?(0)?([1-9]\d*)?(,)?(?:\.(\d+))?([fd%])?$/u;
function _format(x, text) {
    const [, fill = " ", align = _num(x) ? ">" : "<", plus, zero, width = 0, comma, digits = 6, kind] = _FORMAT.exec(text);
    let result = _str(x);
    if (_num(x)) {
        if (kind === "d" && !Number.isInteger(x)) throw new Error(`the format ':${text}' needs a whole number, but it got ${result}`);
        result = kind === "f" ? _fixed(x, Number(digits)) : kind === "%" ? _fixed(x * 100, Number(digits)) : kind === "d" ? _fixed(x, 0) : _inside(Math.abs(x));
        if (comma && /^[\d.]+$/.test(result)) result = result.replace(/^\d+/, whole => whole.replace(/\B(?=(\d{3})+$)/g, ","));
        if (kind === "%") result += "%";
        const sign = x < 0 && /[1-9I]/.test(result) ? "-" : plus ?? "";
        result = sign + (zero ? result.padStart(width - sign.length, "0") : result);
    } else if (plus || zero || comma || kind) {
        throw new Error(`the format ':${text}' needs a number, but it got ${_kind(x)}`);
    }
    const missing = Math.max(width - _size(result), 0), before = align === "<" ? 0 : align === ">" ? missing : Math.floor(missing / 2);
    return fill.repeat(before) + result + fill.repeat(missing - before);
}
// Exactly this many digits. In the middle goes to the even one, like in Python
function _fixed(x, digits) {
    x = Math.abs(x);
    if (!Number.isFinite(x)) return _inside(x);
    if (x >= 1e21) return BigInt(x) + (digits > 0 ? "." + "0".repeat(digits) : "");
    const near = x.toFixed(digits), all = x.toFixed(digits + 60);
    if (!/^50*$/.test(all.slice(all.length - 60)) || Number(near.at(-1)) % 2 === 0) return near;
    return digits === 0 ? all.slice(0, all.length - 61) : all.slice(0, all.length - 60);
}
