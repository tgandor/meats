// Advent of Code 2026 Day 9 -- input parsing and board data structures.
//
// This is intentionally only a draft for reading the board.  It does not
// try to infer which damaged trace ("." tile) has which shape.
//
// Run with standard input:
//     rustc aoc_26_09.rs -o aoc_26_09
//     ./aoc_26_09 < input.txt
//
// Or give the input file as one command-line argument:
//     ./aoc_26_09 input.txt

use std::env;
use std::fs;
use std::io::{self, Read};

// A direction can be known to connect, known not to connect, or unknown.
//
// `Maybe` is used for damaged "." tiles: their shape is unknown, so every
// direction is initially possible.  An inference algorithm could later
// replace a `Maybe` with `Connected` or `No`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ConnectionState {
    Connected,
    Maybe,
    No,
}

// The four directions of one board tile.
//
// We keep the fields in NESW order in the comments, but the field names
// make their meaning clear without relying on array indexes.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Directions {
    north: ConnectionState,
    east: ConnectionState,
    south: ConnectionState,
    west: ConnectionState,
}

// One board position.
//
// `symbol` keeps the original input character.  `directions` describes
// whether the tile shape is known to connect in each direction.
//
// For an explicit trace shape, `Connected` means that this tile's shape
// points in that direction.  It does not mean that the neighboring tile
// has already been checked; that would belong to the inference/solution
// algorithm.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Cell {
    symbol: char,
    directions: Directions,
}

// A 2D board represented by a Vec of rows.
//
// `Vec<Vec<Cell>>` is a "vector of vectors": the outer vector has one item
// per row, and each inner vector has one Cell per column.
struct Board {
    cells: Vec<Vec<Cell>>,
    width: usize,
    height: usize,
}

fn main() {
    if let Err(message) = run() {
        eprintln!("Error: {}", message);
        std::process::exit(1);
    }
}

fn run() -> Result<(), String> {
    // `env::args()` returns the program name first, so we skip it.
    let arguments: Vec<String> = env::args().skip(1).collect();

    if arguments.len() > 1 {
        return Err(
            "expected no arguments (standard input) or one input-file path".to_string(),
        );
    }

    let input = if let Some(path) = arguments.first() {
        // A CLI path means read that file.
        fs::read_to_string(path)
            .map_err(|error| format!("could not read '{}': {}", path, error))?
    } else {
        // No CLI path means read all text from standard input.
        let mut input = String::new();
        io::stdin()
            .read_to_string(&mut input)
            .map_err(|error| format!("could not read standard input: {}", error))?;
        input
    };

    let board = parse_board(&input)?;

    // This print is only a small IO check.  The solution algorithm would
    // inspect board.cells and update direction states from here.
    print_board(&board);
    Ok(())
}

// Parse the complete input text into a rectangular Board.
fn parse_board(input: &str) -> Result<Board, String> {
    let mut rows: Vec<Vec<Cell>> = Vec::new();
    let mut width: Option<usize> = None;

    // `str::lines()` removes line endings.  A trailing newline does not
    // create an extra empty row.
    for (line_index, line) in input.lines().enumerate() {
        let mut row: Vec<Cell> = Vec::new();

        for (column_index, symbol) in line.chars().enumerate() {
            let directions = directions_for_symbol(symbol).ok_or_else(|| {
                format!(
                    "unknown symbol '{}' at row {}, column {}",
                    symbol,
                    line_index + 1,
                    column_index + 1
                )
            })?;

            row.push(Cell {
                symbol,
                directions,
            });
        }

        // Every row must have the same number of columns.
        match width {
            None => width = Some(row.len()),
            Some(expected_width) if row.len() == expected_width => {}
            Some(expected_width) => {
                return Err(format!(
                    "row {} has {} columns, expected {}",
                    line_index + 1,
                    row.len(),
                    expected_width
                ));
            }
        }

        rows.push(row);
    }

    let height = rows.len();
    let width = width.unwrap_or(0);

    if height == 0 || width == 0 {
        return Err("input board is empty".to_string());
    }

    Ok(Board {
        cells: rows,
        width,
        height,
    })
}

// Convert one input character to the four direction states.
//
// The trace shapes from the task description are:
//   | : north + south
//   - : east + west
//   F : south + east
//   7 : south + west
//   L : north + east
//   J : north + west
//
// `.` is damaged: no shape is known yet, so every direction is Maybe.
// `#` is an obstruction: no direction can connect.
fn directions_for_symbol(symbol: char) -> Option<Directions> {
    let connected = ConnectionState::Connected;
    let maybe = ConnectionState::Maybe;
    let no = ConnectionState::No;

    let directions = match symbol {
        '#' => Directions {
            north: no,
            east: no,
            south: no,
            west: no,
        },
        '.' => Directions {
            north: maybe,
            east: maybe,
            south: maybe,
            west: maybe,
        },
        '|' => Directions {
            north: connected,
            east: no,
            south: connected,
            west: no,
        },
        '-' => Directions {
            north: no,
            east: connected,
            south: no,
            west: connected,
        },
        'F' => Directions {
            north: no,
            east: connected,
            south: connected,
            west: no,
        },
        '7' => Directions {
            north: no,
            east: no,
            south: connected,
            west: connected,
        },
        'L' => Directions {
            north: connected,
            east: connected,
            south: no,
            west: no,
        },
        'J' => Directions {
            north: connected,
            east: no,
            south: no,
            west: connected,
        },
        _ => return None,
    };

    Some(directions)
}

// Convert one input symbol to its display character.
//
// These are Unicode characters, so Rust source can contain them directly.
// The corner shapes are drawn in the same orientation as their connections:
// F connects south/east, so it is drawn as ┌.
fn display_symbol(symbol: char) -> char {
    match symbol {
        '#' => '█', // Full block
        '.' => '·', // Middle dot
        '|' => '│', // Vertical box drawing
        '-' => '─', // Horizontal box drawing
        'F' => '┌', // South + east
        '7' => '┐', // South + west
        'L' => '└', // North + east
        'J' => '┘', // North + west
        _ => symbol, // The parser has already rejected unknown symbols.
    }
}

// A tiny output helper used only to prove that the input was parsed.
fn print_board(board: &Board) {
    println!("board: {} columns x {} rows", board.width, board.height);

    for row in &board.cells {
        for cell in row {
            print!("{}", display_symbol(cell.symbol));
        }
        println!();
    }
}
