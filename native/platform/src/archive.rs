//! Finds the game files inside the downloaded archive, so they are read in place and never unpacked.
//! The archive stores its entries uncompressed: a file is one byte range.

use std::collections::HashMap;
use std::fs::File;
use std::io;
use std::os::unix::fs::FileExt;
use std::path::Path;

const END: &[u8; 4] = b"PK\x05\x06";
const END64: &[u8; 4] = b"PK\x06\x06";
const END64_LOCATOR: &[u8; 4] = b"PK\x06\x07";
const CENTRAL: &[u8; 4] = b"PK\x01\x02";
const LOCAL: &[u8; 4] = b"PK\x03\x04";
const MANIFEST: &str = "data/manifest.json";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Entry {
    header: u64,
    pub(crate) size: u64,
}

fn bad(message: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, format!("game archive: {message}"))
}

fn u16_at(bytes: &[u8], at: usize) -> io::Result<usize> {
    let field = bytes.get(at..at + 2).ok_or_else(|| bad("truncated record"))?;
    Ok(u16::from_le_bytes(field.try_into().unwrap()) as usize)
}

fn u32_at(bytes: &[u8], at: usize) -> io::Result<u64> {
    let field = bytes.get(at..at + 4).ok_or_else(|| bad("truncated record"))?;
    Ok(u32::from_le_bytes(field.try_into().unwrap()) as u64)
}

fn u64_at(bytes: &[u8], at: usize) -> io::Result<u64> {
    let field = bytes.get(at..at + 8).ok_or_else(|| bad("truncated record"))?;
    Ok(u64::from_le_bytes(field.try_into().unwrap()))
}

/// The stored files beside `data/manifest.json`, by their path below `data/`.
pub(crate) fn index(path: &Path) -> io::Result<HashMap<String, Entry>> {
    let file = File::open(path)?;
    let length = file.metadata()?.len();
    let mut tail = vec![0; length.min(65_535 + 22 + 20) as usize];
    let tail_start = length - tail.len() as u64;
    file.read_exact_at(&mut tail, tail_start)?;
    let end = tail.windows(4).rposition(|word| word == END).ok_or_else(|| bad("no end record"))?;
    let (mut size, mut offset) = (u32_at(&tail, end + 12)?, u32_at(&tail, end + 16)?);
    if end >= 20 && &tail[end - 20..end - 16] == END64_LOCATOR {
        let mut end64 = [0; 56];
        file.read_exact_at(&mut end64, u64_at(&tail, end - 12)?)?;
        if &end64[..4] != END64 {
            return Err(bad("no ZIP64 end record"));
        }
        size = u64_at(&end64, 40)?;
        offset = u64_at(&end64, 48)?;
    }
    if offset.checked_add(size).is_none_or(|end| end > length) {
        return Err(bad("the central directory is outside the file"));
    }
    let mut central = vec![0; size as usize];
    file.read_exact_at(&mut central, offset)?;

    let mut entries = Vec::new();
    let mut root = None;
    let mut at = 0;
    while at < central.len() {
        let record = &central[at..];
        if !record.starts_with(CENTRAL) {
            return Err(bad("damaged central directory"));
        }
        let (name_length, extra_length) = (u16_at(record, 28)?, u16_at(record, 30)?);
        let next = 46 + name_length + extra_length + u16_at(record, 32)?;
        let variable = record.get(46..next).ok_or_else(|| bad("truncated record"))?;
        let name = std::str::from_utf8(&variable[..name_length]).map_err(|_| bad("a name is not UTF-8"))?;
        let (mut entry, mut packed) = (Entry { header: u32_at(record, 42)?, size: u32_at(record, 24)? }, u32_at(record, 20)?);
        let mut extra = &variable[name_length..name_length + extra_length];
        while extra.len() >= 4 {
            let (kind, length) = (u16_at(extra, 0)?, u16_at(extra, 2)?);
            let body = extra.get(4..4 + length).ok_or_else(|| bad("truncated extra field"))?;
            if kind == 1 {
                let mut field = 0;
                for value in [&mut entry.size, &mut packed, &mut entry.header] {
                    if *value == u32::MAX as u64 {
                        *value = u64_at(body, field)?;
                        field += 8;
                    }
                }
            }
            extra = &extra[4 + length..];
        }
        if let Some(prefix) = name.strip_suffix(MANIFEST).filter(|prefix| prefix.is_empty() || prefix.ends_with('/')) {
            root = Some(format!("{prefix}data/"));
        }
        if u16_at(record, 10)? == 0 && packed == entry.size {
            entries.push((name.to_owned(), entry));
        }
        at += next;
    }
    let root = root.ok_or_else(|| bad("no data/manifest.json"))?;
    Ok(entries.into_iter().filter_map(|(name, entry)| Some((name.strip_prefix(&root)?.to_owned(), entry))).collect())
}

/// Opens the archive at one entry: the file, and where the entry's bytes start.
pub(crate) fn open(path: &Path, entry: Entry) -> io::Result<(File, u64)> {
    let file = File::open(path)?;
    let mut local = [0; 30];
    file.read_exact_at(&mut local, entry.header)?;
    if &local[..4] != LOCAL {
        return Err(bad("damaged file header"));
    }
    let start = entry.header + 30 + (u16_at(&local, 26)? + u16_at(&local, 28)?) as u64;
    Ok((file, start))
}
