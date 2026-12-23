// The native parts of naga/library/search.naga. They have to do the same thing
package main

import (
	"fmt"
	"io/fs"
	"math"
	"os"
	"path"
	"sort"
	"strings"
	"unicode"
	"unicode/utf8"
)

func searchFiles(th *Thread, a []Value) Value {
	folder := th.place(a[0])
	if info, err := os.Stat(folder); err != nil || !info.IsDir() {
		fail("can't find a folder called " + folder)
	}
	type found struct{ name, text string }
	var all []found
	var skipped []string
	th.wait(func() {
		root := os.DirFS(folder)
		fs.WalkDir(root, ".", func(name string, entry fs.DirEntry, err error) error {
			if err != nil {
				return nil // not allowed to look in there
			}
			if name != "." && (strings.HasPrefix(entry.Name(), ".") || entry.Name() == "naga_env") {
				if entry.IsDir() {
					return fs.SkipDir
				}
				return nil
			}
			end := strings.ToLower(path.Ext(name))
			if entry.IsDir() || end != ".md" && end != ".txt" {
				return nil
			}
			info, err := fs.Stat(root, name)
			if err != nil || info.IsDir() {
				return nil
			}
			if info.Size() > 5_000_000 {
				skipped = append(skipped, name)
				return nil
			}
			if data, err := fs.ReadFile(root, name); err == nil {
				text := strings.ToValidUTF8(string(data), "\ufffd")
				all = append(all, found{name, strings.ReplaceAll(strings.ReplaceAll(text, "\r\n", "\n"), "\r", "\n")})
			}
			return nil
		})
	})
	for _, name := range skipped {
		fmt.Println("search skipped " + name + ", because it's bigger than 5 MB")
	}
	sort.Slice(all, func(i, j int) bool { return all[i].name < all[j].name })
	result := make([]Value, len(all))
	for i, file := range all {
		result[i] = list([]Value{text(file.name), text(file.text)})
	}
	return list(result)
}

// Gives every word in a text to look
func eachWord(s string, look func(word string)) {
	for word := range strings.FieldsFuncSeq(strings.ToLower(s), func(c rune) bool { return !unicode.IsLetter(c) && !unicode.IsNumber(c) }) {
		if utf8.RuneCountInString(word) > 3 {
			word = strings.TrimSuffix(word, "s")
		}
		look(word)
	}
}

func searchBest(th *Thread, a []Value) Value {
	texts := a[0].p.(*List).items
	wanted := map[string]int{}
	var order []string
	eachWord(a[1].p.(string), func(word string) {
		if _, found := wanted[word]; !found {
			wanted[word] = len(order)
			order = append(order, word)
		}
	})
	size := len(order)
	counts, lengths, with, total := make([]float64, len(texts)*size), make([]float64, len(texts)), make([]float64, size), 0.0
	for i, x := range texts {
		th.tick()
		s, ok := x.p.(string)
		if !ok {
			fail("search needs a list of strings")
		}
		row := counts[i*size : (i+1)*size]
		eachWord(s, func(word string) {
			lengths[i]++
			if j, found := wanted[word]; found {
				if row[j]++; row[j] == 1 {
					with[j]++
				}
			}
		})
		total += lengths[i]
	}
	type rank struct {
		score float64
		place int
	}
	var ranked []rank
	many := float64(len(texts))
	for i := range texts {
		score := 0.0
		for j, times := range counts[i*size : (i+1)*size] {
			if times > 0 {
				rare := math.Log(1 + (many-with[j]+0.5)/(with[j]+0.5))
				score += rare * times * 2.2 / (times + 1.2*(0.25+0.75*lengths[i]*many/total))
			}
		}
		if score > 0 {
			ranked = append(ranked, rank{score, i})
		}
	}
	sort.SliceStable(ranked, func(i, j int) bool { return ranked[i].score > ranked[j].score })
	result := []Value{}
	for _, r := range ranked[:min(len(ranked), max(0, int(a[2].n)))] {
		result = append(result, number(float64(r.place)))
	}
	return list(result)
}
