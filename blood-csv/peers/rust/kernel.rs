//! Tiny RFC 4180 scan+aggregate kernel for language comparison (not a SQL engine).
//! Usage: bcsv-kernel count FILE
//!        bcsv-kernel sum FILE COLINDEX
//!        bcsv-kernel groupsum FILE GROUPCOL SUMCOL
//!
//! Quote handling matches the C++ kernel at record/field boundaries (`"`, `""`,
//! quoted newlines). Interior `""` is left as two bytes in the field slice
//! (C++ unescapes to one `"`). Numeric bench files have no quoted fields.

use std::collections::HashMap;
use std::env;
use std::fs;
use std::process;

fn parse_records(buf: &[u8]) -> impl Iterator<Item = Vec<&[u8]>> {
    RecordIter { buf, i: 0, first: true }
}

struct RecordIter<'a> {
    buf: &'a [u8],
    i: usize,
    first: bool,
}

impl<'a> Iterator for RecordIter<'a> {
    type Item = Vec<&'a [u8]>;
    fn next(&mut self) -> Option<Self::Item> {
        if self.i >= self.buf.len() {
            return None;
        }
        let mut fields: Vec<&'a [u8]> = Vec::new();
        loop {
            if self.i >= self.buf.len() {
                if fields.is_empty() {
                    return None;
                }
                break;
            }
            if self.buf[self.i] == b'"' {
                self.i += 1;
                let start = self.i;
                loop {
                    if self.i >= self.buf.len() {
                        break;
                    }
                    if self.buf[self.i] == b'"' {
                        if self.i + 1 < self.buf.len() && self.buf[self.i + 1] == b'"' {
                            self.i += 2;
                            continue;
                        }
                        let end = self.i;
                        self.i += 1;
                        fields.push(&self.buf[start..end]);
                        break;
                    }
                    self.i += 1;
                }
            } else {
                let start = self.i;
                while self.i < self.buf.len()
                    && self.buf[self.i] != b','
                    && self.buf[self.i] != b'\n'
                    && self.buf[self.i] != b'\r'
                {
                    self.i += 1;
                }
                fields.push(&self.buf[start..self.i]);
            }
            if self.i >= self.buf.len() {
                break;
            }
            if self.buf[self.i] == b',' {
                self.i += 1;
                continue;
            }
            if self.buf[self.i] == b'\r' {
                self.i += 1;
            }
            if self.i < self.buf.len() && self.buf[self.i] == b'\n' {
                self.i += 1;
            }
            break;
        }
        if self.first {
            self.first = false;
            return self.next();
        }
        Some(fields)
    }
}

fn parse_i64(b: &[u8]) -> i64 {
    let s = std::str::from_utf8(b).unwrap_or("");
    s.parse().unwrap_or(0)
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 3 {
        eprintln!("usage: bcsv-kernel count|sum|groupsum FILE [cols]");
        process::exit(2);
    }
    let buf = fs::read(&args[2]).expect("read");
    match args[1].as_str() {
        "count" => {
            let n = parse_records(&buf).count();
            println!("c\n{n}");
        }
        "sum" => {
            let col: usize = args[3].parse().unwrap();
            let mut s: i64 = 0;
            for rec in parse_records(&buf) {
                if col < rec.len() {
                    s = s.saturating_add(parse_i64(rec[col]));
                }
            }
            println!("s\n{s}");
        }
        "groupsum" => {
            let g: usize = args[3].parse().unwrap();
            let c: usize = args[4].parse().unwrap();
            let mut map: HashMap<Vec<u8>, i64> = HashMap::new();
            for rec in parse_records(&buf) {
                if g < rec.len() && c < rec.len() {
                    *map.entry(rec[g].to_vec()).or_insert(0) += parse_i64(rec[c]);
                }
            }
            println!("k,s");
            for (k, v) in map {
                println!("{},{v}", String::from_utf8_lossy(&k));
            }
        }
        _ => process::exit(2),
    }
}
