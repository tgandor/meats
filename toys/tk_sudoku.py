import json
import random
import sys
import tkinter as tk
from tkinter import messagebox, filedialog
import pycosat
from itertools import combinations, chain
import time


def var_to_val(var):
    var -= 1
    return var // 81, var // 9 % 9, var % 9


def val_to_var(row, col, val):
    return 81 * row + 9 * col + val + 1


def one_and_only_one(values):
    yield values
    for a, b in combinations(values, 2):
        yield [-a, -b]


def build_sudoku_clauses():
    def one_digit_per_field():
        for row in range(9):
            for col in range(9):
                yield from one_and_only_one(
                    [val_to_var(row, col, val) for val in range(9)]
                )

    def one_digit_per_row():
        for col in range(9):
            for val in range(9):
                yield from one_and_only_one(
                    [val_to_var(row, col, val) for row in range(9)]
                )

    def one_digit_per_col():
        for row in range(9):
            for val in range(9):
                yield from one_and_only_one(
                    [val_to_var(row, col, val) for col in range(9)]
                )

    def square(sx, sy):
        for row in range(3 * sx, 3 * sx + 3):
            for col in range(3 * sy, 3 * sy + 3):
                yield row, col

    def one_digit_per_square():
        for sx in range(3):
            for sy in range(3):
                for val in range(9):
                    yield from one_and_only_one(
                        [val_to_var(row, col, val) for row, col in square(sx, sy)]
                    )

    return list(
        chain(
            one_digit_per_field(),
            one_digit_per_row(),
            one_digit_per_col(),
            one_digit_per_square(),
        )
    )


BASE_CLAUSES = build_sudoku_clauses()


def solve_sudoku_logic(grid_matrix):
    """
    Przyjmuje listę list 9x9 (int), gdzie 0 to puste pole.
    Zwraca (rozwiązana_macierz_lub_None, is_unique).
    is_unique=True oznacza dokładnie jedno rozwiązanie.
    """
    clauses = BASE_CLAUSES[:]

    for r in range(9):
        for c in range(9):
            val = grid_matrix[r][c]
            if val != 0:
                clauses.append([val_to_var(r, c, val - 1)])

    solution = pycosat.solve(clauses)

    if solution == "UNSAT":
        return None, True

    result_grid = [[0] * 9 for _ in range(9)]
    for var in solution:
        if var > 0:
            r, c, v = var_to_val(var)
            result_grid[r][c] = v + 1

    blocking_clause = [-v for v in solution]
    clauses.append(blocking_clause)
    second = pycosat.solve(clauses)
    is_unique = (second == "UNSAT")

    return result_grid, is_unique


# ── cell canvas geometry ─────────────────────────────────────────────────────

CELL_SIZE = 48
BIG_FONT = ("Helvetica", 22, "bold")
MARK_FONT = ("Helvetica", 9)

# Mark types
MARK_DIGIT = "digit"
MARK_DOT = "dot"
MARK_VLINE = "vline"
MARK_HLINE = "hline"

_MARK_SYMBOLS = {
    MARK_DOT: "•",    # U+2022 bullet
    MARK_VLINE: "|",
    MARK_HLINE: "−",  # U+2212 minus sign
}


def mark_symbol(digit, mark_type):
    if mark_type == MARK_DIGIT:
        return str(digit)
    return _MARK_SYMBOLS.get(mark_type, "")


def mark_xy(digit):
    """Returns (x, y) pixel position inside a CELL_SIZE×CELL_SIZE canvas for digit 1-9."""
    col = (digit - 1) % 3
    row = (digit - 1) // 3
    x = (col + 0.5) * CELL_SIZE / 3
    y = (row + 0.5) * CELL_SIZE / 3
    return x, y


# --- INTERFEJS GRAFICZNY (GUI) ---


class ModernSudokuApp:
    def __init__(self, root):
        self.root = root
        self.root.title("AI Sudoku Solver")
        self.root.configure(bg="#1e1e1e")

        self.COLORS = {
            "bg": "#1e1e1e",
            "cell_bg": "#2d2d2d",
            "highlight": "#3e3e3e",
            "accent": "#007acc",
            "solve_btn": "#4caf50",
            "clear_btn": "#f44336",
            "check_btn": "#ff9800",
            "guess_latest": "#69e781",
            "guess_older": ["#69e781", "#55c96c", "#419f57", "#347e48", "#285f38"],
            "solved_fg": "#4caf50",
            "user_fg": "#ffffff",
            "preset_fg": "#87ceeb",
            "violation_fg": "#ff4444",
            "wrong_fg": "#ff8800",
            "mark_fg": "#999999",
            "grid_line": "#555555",
        }

        self.cells = {}          # (r, c) -> tk.Canvas
        self.grid_data = [[0] * 9 for _ in range(9)]
        self.selected_cell = None
        self.preset_cells = set()
        self.solved_cells = set()
        self.wrong_cells = set()
        # marks[r][c] = dict  digit -> mark_type  (only for empty cells)
        self.marks = [[{} for _ in range(9)] for _ in range(9)]
        self.mark_mode = None    # None | MARK_DIGIT | MARK_DOT | MARK_VLINE | MARK_HLINE
        self.checkpoints = []
        self.guess_depth = {}    # (r, c) -> checkpoint depth
        self.guess_armed = False
        self.check_rules_var = tk.BooleanVar(value=False)

        self._setup_ui()

        if len(sys.argv) > 1:
            self.load_puzzle_from_file(sys.argv[1])

    # ── rendering ────────────────────────────────────────────────────────────

    def _get_fg_color(self, r, c, violations=None):
        if (r, c) in self.preset_cells:
            return self.COLORS["preset_fg"]
        if (r, c) in self.wrong_cells:
            return self.COLORS["wrong_fg"]
        if self.check_rules_var.get():
            if violations is None:
                violations = self._find_violations()
            if (r, c) in violations:
                return self.COLORS["violation_fg"]
        if (r, c) in self.solved_cells:
            return self.COLORS["solved_fg"]
        if (r, c) in self.guess_depth:
            return self._guess_color(self.guess_depth[(r, c)])
        return self.COLORS["user_fg"]

    def _guess_color(self, depth):
        if not self.checkpoints:
            return self.COLORS["guess_latest"]
        offset = len(self.checkpoints) - depth
        palette = self.COLORS["guess_older"]
        return palette[min(offset, len(palette) - 1)]

    def _redraw_cell(self, r, c, violations=None):
        canvas = self.cells[(r, c)]
        canvas.delete("all")
        val = self.grid_data[r][c]
        if val != 0:
            canvas.create_text(
                CELL_SIZE // 2, CELL_SIZE // 2,
                text=str(val),
                font=BIG_FONT,
                fill=self._get_fg_color(r, c, violations),
            )
        else:
            for digit, mtype in self.marks[r][c].items():
                x, y = mark_xy(digit)
                canvas.create_text(
                    x, y,
                    text=mark_symbol(digit, mtype),
                    font=MARK_FONT,
                    fill=self.COLORS["mark_fg"],
                )

    def _redraw_all(self, violations=None):
        if violations is None and self.check_rules_var.get():
            violations = self._find_violations()
        for r in range(9):
            for c in range(9):
                self._redraw_cell(r, c, violations)

    # ── UI setup ─────────────────────────────────────────────────────────────

    def _setup_ui(self):
        main_frame = tk.Frame(self.root, bg=self.COLORS["bg"])
        main_frame.pack(expand=True, fill="both", padx=20, pady=20)

        # Board
        board_frame = tk.Frame(main_frame, bg=self.COLORS["grid_line"], padx=2, pady=2)
        board_frame.pack(side="left", padx=20)

        for r in range(9):
            for c in range(9):
                pad_top = 3 if r % 3 == 0 and r != 0 else 0
                pad_left = 3 if c % 3 == 0 and c != 0 else 0

                cell_frame = tk.Frame(board_frame, bg=self.COLORS["grid_line"], bd=0)
                cell_frame.grid(
                    row=r, column=c,
                    padx=(1 + pad_left, 1),
                    pady=(1 + pad_top, 1),
                )

                canvas = tk.Canvas(
                    cell_frame,
                    width=CELL_SIZE,
                    height=CELL_SIZE,
                    bg=self.COLORS["cell_bg"],
                    highlightthickness=0,
                )
                canvas.pack()
                canvas.bind("<Button-1>", lambda e, row=r, col=c: self.select_cell(row, col))
                canvas.bind("<Button-3>", lambda e, row=r, col=c: self._start_mark_mode(row, col, MARK_DIGIT))
                self.cells[(r, c)] = canvas

        # Control panel
        control_frame = tk.Frame(main_frame, bg=self.COLORS["bg"])
        control_frame.pack(side="right", fill="y", padx=20)

        tk.Label(
            control_frame,
            text="SUDOKU\nSOLVER",
            font=("Helvetica", 30, "bold"),
            bg=self.COLORS["bg"],
            fg=self.COLORS["accent"],
            justify="left",
        ).pack(pady=(0, 30), anchor="w")

        numpad_frame = tk.Frame(control_frame, bg=self.COLORS["bg"])
        numpad_frame.pack(pady=10)

        btn_params = {
            "font": ("Helvetica", 14),
            "width": 4,
            "height": 1,
            "bg": self.COLORS["highlight"],
            "fg": "white",
            "relief": "flat",
            "activebackground": self.COLORS["accent"],
            "activeforeground": "white",
        }

        for i, num in enumerate(range(1, 10)):
            tk.Button(
                numpad_frame,
                text=str(num),
                **btn_params,
                command=lambda n=num: self.set_number(n),
            ).grid(row=i // 3, column=i % 3, padx=5, pady=5)

        tk.Button(
            numpad_frame, text="⌫", **btn_params, command=lambda: self.set_number(0)
        ).grid(row=3, column=1, padx=5, pady=5)

        action_frame = tk.Frame(control_frame, bg=self.COLORS["bg"])
        action_frame.pack(pady=20, fill="x")

        tk.Button(
            action_frame,
            text="ROZWIĄŻ",
            font=("Helvetica", 14, "bold"),
            bg=self.COLORS["solve_btn"],
            fg="white", relief="flat", height=2,
            command=self.solve_action,
        ).pack(fill="x", pady=5)

        tk.Button(
            action_frame,
            text="RESETUJ",
            font=("Helvetica", 12),
            bg=self.COLORS["clear_btn"],
            fg="white", relief="flat",
            command=self.reset_board,
        ).pack(fill="x", pady=5)

        tk.Button(
            action_frame,
            text="SPRAWDŹ",
            font=("Helvetica", 12),
            bg=self.COLORS["check_btn"],
            fg="white", relief="flat",
            command=self.check_action,
        ).pack(fill="x", pady=5)

        tk.Button(
            action_frame,
            text="HINT",
            font=("Helvetica", 12),
            bg=self.COLORS["highlight"],
            fg="white", relief="flat",
            command=self.hint_action,
        ).pack(fill="x", pady=5)

        self.guess_button = tk.Button(
            action_frame,
            text="ZGADNIJ",
            font=("Helvetica", 12),
            bg=self.COLORS["highlight"],
            fg="white", relief="flat",
            command=self.arm_guess,
        )
        self.guess_button.pack(fill="x", pady=5)

        tk.Button(
            action_frame,
            text="COFNIJ DO PUNKTU",
            font=("Helvetica", 12),
            bg=self.COLORS["clear_btn"],
            fg="white", relief="flat",
            command=self.revert_checkpoint,
        ).pack(fill="x", pady=5)

        tk.Button(
            action_frame,
            text="ZAPISZ .TXT",
            font=("Helvetica", 12),
            bg=self.COLORS["highlight"],
            fg="white", relief="flat",
            command=self.save_puzzle,
        ).pack(fill="x", pady=5)

        tk.Button(
            action_frame,
            text="ZAPISZ GRĘ .SUD",
            font=("Helvetica", 12),
            bg=self.COLORS["highlight"],
            fg="white", relief="flat",
            command=self.save_game,
        ).pack(fill="x", pady=5)

        tk.Checkbutton(
            control_frame,
            text="Sprawdzaj reguły",
            variable=self.check_rules_var,
            command=self._on_check_rules_toggle,
            bg=self.COLORS["bg"], fg="white",
            selectcolor=self.COLORS["highlight"],
            activebackground=self.COLORS["bg"],
            activeforeground="white",
            font=("Helvetica", 11),
        ).pack(anchor="w", pady=(10, 0))

        tk.Button(
            control_frame,
            text="?",
            font=("Helvetica", 12, "bold"),
            bg=self.COLORS["highlight"],
            fg="white",
            relief="flat",
            width=3,
            command=self._show_help,
        ).pack(anchor="w", pady=(14, 0))

        self.root.bind("<Key>", self.handle_keypress)

    # ── cell selection ───────────────────────────────────────────────────────

    def select_cell(self, r, c):
        if self.selected_cell:
            pr, pc = self.selected_cell
            self.cells[(pr, pc)].config(bg=self.COLORS["cell_bg"])
        self.selected_cell = (r, c)
        self.cells[(r, c)].config(bg=self.COLORS["accent"])
        self.mark_mode = None
        self.root.focus_set()  # return keyboard focus to root so <Key> binding fires

    def _find_hint_cells(self):
        hint_cells = set()

        def digit_is_candidate(r, c, digit):
            if self.grid_data[r][c] != 0:
                return False
            if digit in self.grid_data[r]:
                return False
            if any(self.grid_data[rr][c] == digit for rr in range(9)):
                return False
            box_r, box_c = 3 * (r // 3), 3 * (c // 3)
            if any(
                self.grid_data[rr][cc] == digit
                for rr in range(box_r, box_r + 3)
                for cc in range(box_c, box_c + 3)
            ):
                return False
            return True

        def only_candidate_in_unit(r, c, digit, unit_cells):
            return all(
                (rr, cc) == (r, c) or not digit_is_candidate(rr, cc, digit)
                for rr, cc in unit_cells
            )

        for r in range(9):
            for c in range(9):
                if self.grid_data[r][c] != 0:
                    continue
                for digit in range(1, 10):
                    if not digit_is_candidate(r, c, digit):
                        continue
                    row_cells = [(r, cc) for cc in range(9)]
                    col_cells = [(rr, c) for rr in range(9)]
                    box_r, box_c = 3 * (r // 3), 3 * (c // 3)
                    box_cells = [
                        (rr, cc)
                        for rr in range(box_r, box_r + 3)
                        for cc in range(box_c, box_c + 3)
                    ]
                    if (
                        only_candidate_in_unit(r, c, digit, row_cells)
                        or only_candidate_in_unit(r, c, digit, col_cells)
                        or only_candidate_in_unit(r, c, digit, box_cells)
                    ):
                        hint_cells.add((r, c))
                        break
        return hint_cells

    def hint_action(self):
        hint_cells = self._find_hint_cells()
        if not hint_cells:
            messagebox.showinfo("Wskazówka", "brak wskazówek")
            return
        self.select_cell(*random.choice(tuple(hint_cells)))

    # ── number input ─────────────────────────────────────────────────────────

    def set_number(self, num):
        if not self.selected_cell:
            return
        r, c = self.selected_cell
        if (r, c) in self.preset_cells:
            return

        val = int(num)
        if val == 0 and self.guess_armed:
            self.guess_armed = False
            self.guess_button.config(
                text="ZGADNIJ",
                bg=self.COLORS["highlight"],
            )
        if val != 0 and self.guess_armed:
            self._create_checkpoint()
            depth = len(self.checkpoints)
            self.guess_depth[(r, c)] = depth
            self.guess_armed = False
            self.guess_button.config(
                text="ZGADNIJ",
                bg=self.COLORS["highlight"],
            )

        self.grid_data[r][c] = val
        self.marks[r][c].clear()
        self.wrong_cells.discard((r, c))
        self.solved_cells.discard((r, c))
        if val == 0:
            self.guess_depth.pop((r, c), None)

        if val != 0:
            self._cleanup_marks_for_digit(r, c, val)

        violations = self._find_violations() if self.check_rules_var.get() else None
        self._redraw_cell(r, c, violations)
        if violations is not None:
            # Refresh all cells so violation highlights stay consistent
            for rr in range(9):
                for cc in range(9):
                    if (rr, cc) != (r, c) and self.grid_data[rr][cc] != 0:
                        self._redraw_cell(rr, cc, violations)

    def arm_guess(self):
        if not self.selected_cell:
            messagebox.showinfo("Zgadnij", "Najpierw wybierz pustą komórkę.")
            return
        r, c = self.selected_cell
        if (r, c) in self.preset_cells:
            messagebox.showinfo("Zgadnij", "Nie można oznaczyć jako zgadnięcia cyfry początkowej.")
            return

        self.guess_armed = not self.guess_armed
        if self.guess_armed:
            self.guess_button.config(
                text="ZGADNIJ: WYBIERZ CYFRĘ",
                bg=self.COLORS["guess_latest"],
            )
        else:
            self.guess_button.config(
                text="ZGADNIJ",
                bg=self.COLORS["highlight"],
            )

    def _create_checkpoint(self):
        snapshot = {
            "grid": [row[:] for row in self.grid_data],
            "marks": [[dict(cell_marks) for cell_marks in row] for row in self.marks],
            "guess_depth": dict(self.guess_depth),
            "wrong_cells": set(self.wrong_cells),
            "solved_cells": set(self.solved_cells),
        }
        self.checkpoints.append(snapshot)

    def revert_checkpoint(self):
        if not self.checkpoints:
            messagebox.showinfo("Cofnij", "Brak punktu kontrolnego do przywrócenia.")
            return

        snapshot = self.checkpoints.pop()
        self.grid_data = [row[:] for row in snapshot["grid"]]
        self.marks = [[dict(cell_marks) for cell_marks in row] for row in snapshot["marks"]]
        self.guess_depth = dict(snapshot["guess_depth"])
        self.wrong_cells = set(snapshot["wrong_cells"])
        self.solved_cells = set(snapshot["solved_cells"])
        self.guess_armed = False
        self.mark_mode = None
        self.guess_button.config(
            text="ZGADNIJ",
            bg=self.COLORS["highlight"],
        )
        self._redraw_all()
        messagebox.showinfo(
            "Cofnij",
            "Przywrócono stan przed ostatnim zgadnięciem.",
        )

    def _cleanup_marks_for_digit(self, r, c, digit):
        """Remove marks for `digit` from every peer (same row, col, 3×3 box)."""
        box_r, box_c = 3 * (r // 3), 3 * (c // 3)
        peers = set(
            [(r, cc) for cc in range(9)]
            + [(rr, c) for rr in range(9)]
            + [(rr, cc)
               for rr in range(box_r, box_r + 3)
               for cc in range(box_c, box_c + 3)]
        )
        for rr, cc in peers:
            if digit in self.marks[rr][cc]:
                del self.marks[rr][cc][digit]
                if self.grid_data[rr][cc] == 0:
                    self._redraw_cell(rr, cc)

    def _show_help(self):
        messagebox.showinfo(
            "Znaczniki",
            "PPM na komórce lub ? + cyfra  →  mała cyfra\n"
            ". + cyfra                      →  · (kropka)\n"
            r"\ lub | lub / + cyfra         →  | (pionowa kreska)" + "\n"
            "- lub _ lub = + cyfra          →  − (pozioma kreska)\n"
            "\nPonowne wpisanie tego samego znacznika — usuwa go.\n"
            "Wpisanie cyfry usuwa konfliktujące znaczniki "
            "z wiersza, kolumny i bloku.\n"
            "\nZGADNIJ tworzy punkt przed wpisaniem jednej cyfry.\n"
            "COFNIJ DO PUNKTU przywraca stan sprzed ostatniego zgadnięcia.",
        )

    # ── mark input ───────────────────────────────────────────────────────────

    def _start_mark_mode(self, r, c, mode):
        self.select_cell(r, c)
        self.mark_mode = mode

    def _set_mark(self, digit, mark_type):
        if not self.selected_cell:
            return
        r, c = self.selected_cell
        if (r, c) in self.preset_cells or self.grid_data[r][c] != 0:
            return
        marks = self.marks[r][c]
        if marks.get(digit) == mark_type:
            del marks[digit]       # toggle off
        else:
            marks[digit] = mark_type
        self._redraw_cell(r, c)

    # ── keyboard ─────────────────────────────────────────────────────────────

    def handle_keypress(self, event):
        if not self.selected_cell:
            return

        char = event.char

        # Consume pending mark mode prefix
        if self.mark_mode is not None:
            if char.isdigit() and char != "0":
                self._set_mark(int(char), self.mark_mode)
            self.mark_mode = None
            return

        if char.isdigit() and char != "0":
            self.set_number(int(char))
            return
        if event.keysym in ("BackSpace", "Delete") or char == "0":
            self.set_number(0)
            return

        # Mark-mode prefix keys
        if char == "?":
            self.mark_mode = MARK_DIGIT
            return
        if char == ".":
            self.mark_mode = MARK_DOT
            return
        if char and char in r"\|/":
            self.mark_mode = MARK_VLINE
            return
        if char and char in "-_=":
            self.mark_mode = MARK_HLINE
            return

        # Arrow navigation (runs even after digit input, intentionally)
        r, c = self.selected_cell
        if event.keysym == "Up":
            r = (r - 1) % 9
        elif event.keysym == "Down":
            r = (r + 1) % 9
        elif event.keysym == "Left":
            c = (c - 1) % 9
        elif event.keysym == "Right":
            c = (c + 1) % 9
        else:
            return
        self.select_cell(r, c)

    # ── board management ─────────────────────────────────────────────────────

    def reset_board(self):
        self.checkpoints.clear()
        self.guess_depth.clear()
        self.guess_armed = False
        self.guess_button.config(
            text="ZGADNIJ",
            bg=self.COLORS["highlight"],
        )
        if self.solved_cells:
            # Level 1: remove only algorithm-filled cells
            for r, c in self.solved_cells:
                self.grid_data[r][c] = 0
                self._redraw_cell(r, c)
            self.solved_cells.clear()
        elif any(
            self.grid_data[r][c] != 0 or bool(self.marks[r][c])
            for r in range(9)
            for c in range(9)
            if (r, c) not in self.preset_cells
        ):
            # Level 2: remove user digits and user marks, keep presets
            for r in range(9):
                for c in range(9):
                    if (r, c) not in self.preset_cells:
                        was_filled = self.grid_data[r][c] != 0 or bool(self.marks[r][c])
                        self.grid_data[r][c] = 0
                        self.marks[r][c].clear()
                        if was_filled:
                            self._redraw_cell(r, c)
            self.wrong_cells.clear()
        else:
            # Level 3: wipe everything
            self.grid_data = [[0] * 9 for _ in range(9)]
            self.marks = [[{} for _ in range(9)] for _ in range(9)]
            self.preset_cells.clear()
            self.solved_cells.clear()
            self.wrong_cells.clear()
            for r in range(9):
                for c in range(9):
                    self.cells[(r, c)].config(bg=self.COLORS["cell_bg"])
                    self._redraw_cell(r, c)

        self.selected_cell = None
        self.mark_mode = None

    # ── solving ──────────────────────────────────────────────────────────────

    def solve_action(self):
        self.guess_armed = False
        self.guess_button.config(
            text="ZGADNIJ",
            bg=self.COLORS["highlight"],
        )
        input_grid = [row[:] for row in self.grid_data]
        solution, is_unique = solve_sudoku_logic(input_grid)

        if solution is None:
            messagebox.showerror("Błąd", "To Sudoku nie ma rozwiązania lub jest sprzeczne!")
            return

        if not is_unique:
            messagebox.showwarning(
                "Wiele rozwiązań",
                "To Sudoku jest niedookreślone — istnieje wiele rozwiązań.\n"
                "Poniżej pokazano jedno z możliwych.",
            )
        self.wrong_cells.clear()
        self.solved_cells.clear()
        self.animate_solution(input_grid, solution)

    def animate_solution(self, original, solved, idx=0):
        if idx >= 81:
            return
        r, c = idx // 9, idx % 9
        if original[r][c] == 0:
            val = solved[r][c]
            self.grid_data[r][c] = val
            self.marks[r][c].clear()
            self.solved_cells.add((r, c))
            self._redraw_cell(r, c)
            self.root.update()
            time.sleep(0.02)
        self.root.after(1, lambda: self.animate_solution(original, solved, idx + 1))

    # ── rules / violation check ───────────────────────────────────────────────

    def _find_violations(self):
        violations = set()
        for r in range(9):
            seen = {}
            for c in range(9):
                val = self.grid_data[r][c]
                if val:
                    if val in seen:
                        violations.add((r, c))
                        violations.add((r, seen[val]))
                    else:
                        seen[val] = c
        for c in range(9):
            seen = {}
            for r in range(9):
                val = self.grid_data[r][c]
                if val:
                    if val in seen:
                        violations.add((r, c))
                        violations.add((seen[val], c))
                    else:
                        seen[val] = r
        for sx in range(3):
            for sy in range(3):
                seen = {}
                for r in range(3 * sx, 3 * sx + 3):
                    for c in range(3 * sy, 3 * sy + 3):
                        val = self.grid_data[r][c]
                        if val:
                            if val in seen:
                                violations.add((r, c))
                                violations.add(seen[val])
                            else:
                                seen[val] = (r, c)
        return violations

    def _update_rule_colors(self, violations=None):
        if violations is None:
            violations = self._find_violations()
        for r in range(9):
            for c in range(9):
                if self.grid_data[r][c] != 0:
                    self._redraw_cell(r, c, violations)

    def _on_check_rules_toggle(self):
        violations = self._find_violations() if self.check_rules_var.get() else None
        for r in range(9):
            for c in range(9):
                if self.grid_data[r][c] != 0:
                    self._redraw_cell(r, c, violations)

    # ── correctness check ────────────────────────────────────────────────────

    def check_action(self):
        puzzle_grid = [[0] * 9 for _ in range(9)]
        if self.preset_cells:
            for r, c in self.preset_cells:
                puzzle_grid[r][c] = self.grid_data[r][c]
        else:
            puzzle_grid = [row[:] for row in self.grid_data]

        solution, is_unique = solve_sudoku_logic(puzzle_grid)
        if solution is None:
            messagebox.showerror("Błąd", "Brak rozwiązania dla podanej łamigłówki!")
            return

        if not is_unique:
            messagebox.showinfo(
                "Wiele rozwiązań",
                "To Sudoku jest niedookreślone — istnieje wiele rozwiązań.\n"
                "Żadna wprowadzona cyfra nie może być uznana za błędną.",
            )
            return

        self.wrong_cells.clear()
        wrong_count = 0
        correct_count = 0
        for r in range(9):
            for c in range(9):
                if (r, c) not in self.preset_cells and self.grid_data[r][c] != 0:
                    if self.grid_data[r][c] != solution[r][c]:
                        self.wrong_cells.add((r, c))
                        wrong_count += 1
                    else:
                        correct_count += 1

        violations = self._find_violations() if self.check_rules_var.get() else None
        for r in range(9):
            for c in range(9):
                if self.grid_data[r][c] != 0:
                    self._redraw_cell(r, c, violations)

        if wrong_count == 0 and correct_count == 0:
            messagebox.showinfo("Sprawdź", "Nie wprowadzono żadnych cyfr do sprawdzenia.")
        elif wrong_count == 0:
            messagebox.showinfo("Sprawdź", f"Wszystkie {correct_count} wprowadzonych cyfr są poprawne!")
        else:
            messagebox.showwarning(
                "Sprawdź",
                f"Znaleziono {wrong_count} błędnych cyfr (zaznaczone na pomarańczowo).",
            )

    # ── file loading ─────────────────────────────────────────────────────────

    @staticmethod
    def _serialize_cells(cells):
        return [list(cell) for cell in sorted(cells)]

    @staticmethod
    def _serialize_guess_depth(guess_depth):
        return [[r, c, depth] for (r, c), depth in sorted(guess_depth.items())]

    def _serialize_marks(self, marks):
        return [
            [
                {str(digit): mark_type for digit, mark_type in cell_marks.items()}
                for cell_marks in row
            ]
            for row in marks
        ]

    def _serialize_checkpoint(self, checkpoint):
        return {
            "grid": checkpoint["grid"],
            "marks": self._serialize_marks(checkpoint["marks"]),
            "guess_depth": self._serialize_guess_depth(checkpoint["guess_depth"]),
            "wrong_cells": self._serialize_cells(checkpoint["wrong_cells"]),
            "solved_cells": self._serialize_cells(checkpoint["solved_cells"]),
        }

    def save_game(self):
        filename = filedialog.asksaveasfilename(
            title="Zapisz grę Sudoku",
            defaultextension=".sud",
            filetypes=[("Zapis gry Sudoku", "*.sud"), ("Wszystkie pliki", "*.*")],
        )
        if not filename:
            return

        state = {
            "format": "tk_sudoku_game",
            "version": 1,
            "grid": self.grid_data,
            "preset_cells": self._serialize_cells(self.preset_cells),
            "solved_cells": self._serialize_cells(self.solved_cells),
            "wrong_cells": self._serialize_cells(self.wrong_cells),
            "marks": self._serialize_marks(self.marks),
            "checkpoints": [
                self._serialize_checkpoint(checkpoint)
                for checkpoint in self.checkpoints
            ],
            "guess_depth": self._serialize_guess_depth(self.guess_depth),
            "guess_armed": self.guess_armed,
            "selected_cell": list(self.selected_cell) if self.selected_cell else None,
            "mark_mode": self.mark_mode,
            "check_rules": self.check_rules_var.get(),
        }
        try:
            with open(filename, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2)
                f.write("\n")
        except OSError as e:
            messagebox.showerror("Zapisz grę", f"Nie można zapisać pliku: {e}")
            return

        messagebox.showinfo("Zapisz grę", f"Zapisano grę do:\n{filename}")

    @staticmethod
    def _decode_grid(grid):
        if (
            not isinstance(grid, list)
            or len(grid) != 9
            or any(not isinstance(row, list) or len(row) != 9 for row in grid)
            or any(type(value) is not int or not 0 <= value <= 9
                   for row in grid for value in row)
        ):
            raise ValueError("plansza musi zawierać 9 wierszy po 9 cyfr z zakresu 0–9")
        return [row[:] for row in grid]

    @staticmethod
    def _decode_cells(cells, item_size=2):
        if not isinstance(cells, list):
            raise ValueError("nieprawidłowa lista komórek")
        result = set()
        for item in cells:
            if (
                not isinstance(item, list)
                or len(item) != item_size
                or any(type(value) is not int for value in item)
                or not 0 <= item[0] < 9
                or not 0 <= item[1] < 9
            ):
                raise ValueError("nieprawidłowa pozycja komórki")
            result.add(tuple(item))
        return result

    @classmethod
    def _decode_guess_depth(cls, values):
        decoded = cls._decode_cells(values, item_size=3)
        guess_depth = {}
        for r, c, depth in decoded:
            if depth < 1:
                raise ValueError("nieprawidłowa głębokość zgadnięcia")
            guess_depth[(r, c)] = depth
        return guess_depth

    @staticmethod
    def _decode_marks(marks):
        valid_mark_types = {MARK_DIGIT, MARK_DOT, MARK_VLINE, MARK_HLINE}
        if (
            not isinstance(marks, list)
            or len(marks) != 9
            or any(not isinstance(row, list) or len(row) != 9 for row in marks)
        ):
            raise ValueError("znaczniki muszą zawierać 9 wierszy po 9 komórek")

        decoded = [[{} for _ in range(9)] for _ in range(9)]
        for r, row in enumerate(marks):
            for c, cell_marks in enumerate(row):
                if not isinstance(cell_marks, dict):
                    raise ValueError("nieprawidłowy zestaw znaczników")
                for digit, mark_type in cell_marks.items():
                    try:
                        digit = int(digit)
                    except (TypeError, ValueError):
                        raise ValueError("nieprawidłowa cyfra znacznika") from None
                    if not 1 <= digit <= 9 or mark_type not in valid_mark_types:
                        raise ValueError("nieprawidłowy typ znacznika")
                    decoded[r][c][digit] = mark_type
        return decoded

    @classmethod
    def _decode_checkpoint(cls, checkpoint):
        if not isinstance(checkpoint, dict):
            raise ValueError("nieprawidłowy punkt kontrolny")
        return {
            "grid": cls._decode_grid(checkpoint["grid"]),
            "marks": cls._decode_marks(checkpoint["marks"]),
            "guess_depth": cls._decode_guess_depth(checkpoint["guess_depth"]),
            "wrong_cells": cls._decode_cells(checkpoint["wrong_cells"]),
            "solved_cells": cls._decode_cells(checkpoint["solved_cells"]),
        }

    @classmethod
    def _decode_game_state(cls, state):
        if (
            not isinstance(state, dict)
            or state.get("format") != "tk_sudoku_game"
            or state.get("version") != 1
        ):
            raise ValueError("nieznany format lub wersja pliku gry")

        guess_armed = state["guess_armed"]
        check_rules = state["check_rules"]
        if type(guess_armed) is not bool or type(check_rules) is not bool:
            raise ValueError("nieprawidłowy stan opcji gry")
        selected_cell = state["selected_cell"]
        if selected_cell is not None:
            selected = cls._decode_cells([selected_cell])
            selected_cell = next(iter(selected))

        mark_mode = state["mark_mode"]
        if mark_mode not in (None, MARK_DIGIT, MARK_DOT, MARK_VLINE, MARK_HLINE):
            raise ValueError("nieprawidłowy tryb znacznika")
        checkpoints = state["checkpoints"]
        if not isinstance(checkpoints, list):
            raise ValueError("nieprawidłowa lista punktów kontrolnych")

        return {
            "grid": cls._decode_grid(state["grid"]),
            "preset_cells": cls._decode_cells(state["preset_cells"]),
            "solved_cells": cls._decode_cells(state["solved_cells"]),
            "wrong_cells": cls._decode_cells(state["wrong_cells"]),
            "marks": cls._decode_marks(state["marks"]),
            "checkpoints": [cls._decode_checkpoint(item) for item in checkpoints],
            "guess_depth": cls._decode_guess_depth(state["guess_depth"]),
            "guess_armed": guess_armed,
            "selected_cell": selected_cell,
            "mark_mode": mark_mode,
            "check_rules": check_rules,
        }

    def _load_game_from_file(self, filename):
        try:
            with open(filename, encoding="utf-8") as f:
                state = self._decode_game_state(json.load(f))
        except OSError as e:
            messagebox.showerror("Błąd", f"Nie można otworzyć pliku: {e}")
            return
        except (json.JSONDecodeError, KeyError, TypeError, ValueError) as e:
            messagebox.showerror("Błąd", f"Nieprawidłowy plik gry: {e}")
            return

        self.grid_data = state["grid"]
        self.preset_cells = state["preset_cells"]
        self.solved_cells = state["solved_cells"]
        self.wrong_cells = state["wrong_cells"]
        self.marks = state["marks"]
        self.checkpoints = state["checkpoints"]
        self.guess_depth = state["guess_depth"]
        self.guess_armed = state["guess_armed"]
        self.selected_cell = state["selected_cell"]
        self.mark_mode = state["mark_mode"]
        self.check_rules_var.set(state["check_rules"])
        self.guess_button.config(
            text="ZGADNIJ: WYBIERZ CYFRĘ" if self.guess_armed else "ZGADNIJ",
            bg=self.COLORS["guess_latest"] if self.guess_armed else self.COLORS["highlight"],
        )
        for r in range(9):
            for c in range(9):
                bg = self.COLORS["accent"] if self.selected_cell == (r, c) else self.COLORS["cell_bg"]
                self.cells[(r, c)].config(bg=bg)
        self._redraw_all()

    def save_puzzle(self):
        if self._find_violations():
            messagebox.showerror(
                "Zapisz",
                "Nie można zapisać planszy z powtarzającymi się cyframi "
                "w wierszu, kolumnie lub bloku 3×3.",
            )
            return

        filename = filedialog.asksaveasfilename(
            title="Zapisz planszę Sudoku",
            defaultextension=".txt",
            filetypes=[("Pliki tekstowe", "*.txt"), ("Wszystkie pliki", "*.*")],
        )
        if not filename:
            return

        lines = [
            "".join("." if self.grid_data[r][c] == 0 else str(self.grid_data[r][c])
                     for c in range(9))
            for r in range(9)
        ]
        try:
            with open(filename, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except OSError as e:
            messagebox.showerror("Zapisz", f"Nie można zapisać pliku: {e}")
            return

        messagebox.showinfo("Zapisz", f"Zapisano planszę do:\n{filename}")

    def load_puzzle_from_file(self, filename):
        if filename.lower().endswith(".sud"):
            self._load_game_from_file(filename)
            return

        try:
            with open(filename, encoding="utf-8") as f:
                content = f.read()
        except OSError as e:
            messagebox.showerror("Błąd", f"Nie można otworzyć pliku: {e}")
            return

        digits = []
        for ch in content:
            if ch.isdigit():
                digits.append(int(ch))
            elif ch == ".":
                digits.append(0)

        if len(digits) != 81:
            messagebox.showerror(
                "Błąd",
                f"Plik musi zawierać dokładnie 81 cyfr/kropek (znaleziono {len(digits)}).",
            )
            return

        # Full reset before loading
        self.grid_data = [[0] * 9 for _ in range(9)]
        self.marks = [[{} for _ in range(9)] for _ in range(9)]
        self.preset_cells.clear()
        self.solved_cells.clear()
        self.wrong_cells.clear()
        self.checkpoints.clear()
        self.guess_depth.clear()
        self.guess_armed = False
        self.selected_cell = None
        self.mark_mode = None
        self.guess_button.config(
            text="ZGADNIJ",
            bg=self.COLORS["highlight"],
        )
        for r in range(9):
            for c in range(9):
                self.cells[(r, c)].config(bg=self.COLORS["cell_bg"])
                self._redraw_cell(r, c)

        for i, digit in enumerate(digits):
            r, c = i // 9, i % 9
            self.grid_data[r][c] = digit
            if digit != 0:
                self.preset_cells.add((r, c))
                self._redraw_cell(r, c)


if __name__ == "__main__":
    root = tk.Tk()
    app = ModernSudokuApp(root)
    root.mainloop()
