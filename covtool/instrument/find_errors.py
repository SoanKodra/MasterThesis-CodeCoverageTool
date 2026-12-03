import sys
import tree_sitter_c
from tree_sitter import Language, Parser

parser = Parser(Language(tree_sitter_c.language()))
src = open(sys.argv[1], "rb").read()
tree = parser.parse(src)
lines = src.decode("utf-8", errors="replace").split("\n")

found = []
stack = [tree.root_node]
while stack:
    n = stack.pop()
    if n.type == "ERROR" or n.is_missing:
        found.append(n.start_point[0])
    stack.extend(n.children)

for l in sorted(set(found)):
    print(f"Zeile {l + 1}: {lines[l].strip()[:90]}")
print(f"\n{len(set(found))} Stelle(n) mit Fehler")
