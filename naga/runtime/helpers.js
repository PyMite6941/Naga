const _num = x => typeof x === "number";
const _text = x => typeof x === "string";

function _dict(x) {
    if (typeof x !== "object" || x === null) return false;
    const parent = Object.getPrototypeOf(x);
    return parent === null || parent === Object.prototype;
}

// Things from npm packages (dates, page elements...) follow their own rules
const _foreign = x => (typeof x === "object" || typeof x === "function") && x !== null && !Array.isArray(x) && !_dict(x) && !_own(x);

// What every class in a Naga program extends
class _Object {
    static _fields = [];
    static _side = "both";
    static async _fill() {}
}
const _own = x => x instanceof _Object;
const _classes = {}; // only the ones whose objects can cross the network
function _class(made, name, side, fields) {
    made._name = name;
    made._side = side;
    made._fields = [...made._fields, ...fields];
    if (side === "both") _classes[name] = made;
}
async function _new(made, values) {
    const x = new made();
    if (typeof made.prototype.init === "function") {
        await made._fill(x, {});
        await x.init(...values);
    } else {
        await made._fill(x, Object.fromEntries(values.map((value, i) => [made._fields[i], value])));
    }
    return x;
}
function _count(name, given, amount) {
    if (given.length !== amount) throw new Error(`'${name}' needs ${amount} argument${amount === 1 ? "" : "s"}`);
}
// A method taken from its object still has to know which object it's for
const _taken = new WeakMap();
function _method(x, name) {
    if (!_taken.has(x)) _taken.set(x, {});
    const known = _taken.get(x);
    if (!Object.hasOwn(known, name)) known[name] = Object.assign(x[name].bind(x), { _needs: x[name].length, _word: name });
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
    if (_foreign(box) && typeof box.has === "function") return box.has(x);
    throw new Error("in needs a list, a string or a dictionary");
}
// The page only has a copy of a live variable, so changing it there would do nothing for anyone else
function _changeable(box) {
    if (Object.isFrozen(box)) throw new Error("only a server fn can change a live let");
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
    if (_foreign(x) && typeof x.size === "number") return x.size;
    throw new Error("len needs a list, a string or a dictionary");
}
function _push(box, x) {
    if (!Array.isArray(box)) throw new Error("push needs a list");
    _changeable(box);
    box.push(x);
    _touch();
    return null;
}

const _str = x => (_text(x) ? x : _inside(x));
// An object inside another one is only its name, because objects often know each other
function _inside(x, short = false) {
    if (_text(x)) return JSON.stringify(x);
    if (Array.isArray(x)) return "[" + x.map(item => _inside(item, short)).join(", ") + "]";
    if (_dict(x)) return "{" + Object.keys(x).map(key => JSON.stringify(key) + ": " + _inside(x[key], short)).join(", ") + "}";
    if (_own(x)) return x.constructor._name + (short ? "" : " " + _inside({ ...x }, true));
    return String(x ?? null);
}

// Objects cross the network as a dictionary with the name of their class in it
const _MARK = "naga class";
async function _receive(x) {
    if (Array.isArray(x)) {
        for (let i = 0; i < x.length; i++) x[i] = await _receive(x[i]);
    } else if (_dict(x)) {
        for (const key of Object.keys(x)) if (typeof x[key] === "object") _set(x, key, await _receive(x[key]));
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
    if (_own(x)) {
        const { _name, _side, _fields } = x.constructor;
        if (_side === "both") return { [_MARK]: _name, ...Object.fromEntries(_fields.map(field => [field, _sendable(x[field])])) };
        throw new Error(`'${_name}' is a ${_side} class, so its objects can't be sent. Without the word '${_side}', a class works on both sides.`);
    }
    throw new Error("only numbers, strings, true/false, null, lists and dictionaries can be sent to the server");
}

function _fail(x) {
    throw new Error(_str(x));
}
const _message = error => String(error?.message || error);
function _need_type(x, kind, name) {
    const found = _num(x) ? "num" : _text(x) ? "str" : typeof x === "boolean" ? "bool" : Array.isArray(x) ? "list"
        : _dict(x) ? "dict" : _own(x) ? x.constructor._name : x === null || x === undefined ? "null" : "something else";
    if (found !== kind) throw new Error(`'${name}' has to be a ${kind}, but it got ${found}`);
}
