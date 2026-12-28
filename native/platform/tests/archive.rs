//! Reads game files out of a stored ZIP beside the asset root, as the app leaves it after a download.
use gta5_native_platform::{AssetStore, Manifest, ManifestFile, ARCHIVE_NAME};
use std::fs;

fn put(out: &mut Vec<u8>, central: &mut Vec<u8>, name: &str, data: &[u8], zip64: bool) {
    let header = out.len() as u32;
    let sizes = |to: &mut Vec<u8>| {
        to.extend([0; 4]);
        to.extend((data.len() as u32).to_le_bytes());
        to.extend((data.len() as u32).to_le_bytes());
    };
    out.extend(b"PK\x03\x04\x14\0\0\0\0\0\0\0\0\0");
    sizes(out);
    out.extend((name.len() as u16).to_le_bytes());
    out.extend(5u16.to_le_bytes()); // a local extra field the central record does not have
    out.extend(name.as_bytes());
    out.extend([9, 9, 1, 0, 7]);
    out.extend(data);
    central.extend(b"PK\x01\x02\x14\0\x14\0\0\0\0\0\0\0\0\0");
    sizes(central);
    central.extend((name.len() as u16).to_le_bytes());
    central.extend((if zip64 { 12u16 } else { 0 }).to_le_bytes());
    central.extend([0; 10]);
    central.extend((if zip64 { u32::MAX } else { header }).to_le_bytes());
    central.extend(name.as_bytes());
    if zip64 {
        central.extend([1, 0, 8, 0]);
        central.extend((header as u64).to_le_bytes());
    }
}

#[test]
fn reads_files_in_place_and_prefers_unpacked_ones() {
    let home = std::env::temp_dir().join(format!("gta5-archive-{}", std::process::id()));
    let _ = fs::remove_dir_all(&home);
    let data = home.join("data");
    fs::create_dir_all(data.join("common")).unwrap();
    let (mut zip, mut central) = (Vec::new(), Vec::new());
    put(&mut zip, &mut central, "mirror/data/manifest.json", b"{}", false);
    put(&mut zip, &mut central, "mirror/data/x64/a.rpf", b"0123456789", true);
    put(&mut zip, &mut central, "mirror/data/common/ui.xml", b"stock", false);
    put(&mut zip, &mut central, "mirror/other/data.bin", b"?", false);
    let (start, size) = (zip.len() as u64, central.len() as u64);
    zip.extend(&central);
    let end64 = zip.len() as u64;
    zip.extend(b"PK\x06\x06");
    zip.extend([0; 36]);
    zip.extend(size.to_le_bytes());
    zip.extend(start.to_le_bytes());
    zip.extend(b"PK\x06\x07\0\0\0\0");
    zip.extend(end64.to_le_bytes());
    zip.extend([0; 4]);
    zip.extend(b"PK\x05\x06\0\0\0\0\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff\0\0");
    fs::write(home.join(ARCHIVE_NAME), &zip).unwrap();
    fs::write(data.join("common/ui.xml"), b"patch").unwrap();

    let file = |path: &str, size| ManifestFile::new(path, size, 0);
    let files = vec![file("x64/a.rpf", 10), file("common/ui.xml", 5), file("x64/none.rpf", 3)];
    let mut assets = AssetStore::new(&data, Manifest::new("/game/", "1", files).unwrap()).unwrap();
    let mut page = [0; 4];
    assert_eq!(assets.read_page("x64/a.rpf", 3, &mut page), Ok(4));
    assert_eq!(&page, b"3456");
    assert_eq!(assets.read_page("x64/a.rpf", 8, &mut page), Ok(2));
    assert_eq!(&page[..2], b"89");
    let mut page = [0; 5];
    assert_eq!(assets.read_page("common/ui.xml", 0, &mut page), Ok(5));
    assert_eq!(&page, b"patch");
    assert!(assets.read_page("x64/none.rpf", 0, &mut page).is_err());
    fs::remove_dir_all(&home).unwrap();
}

/// GTA5_ARCHIVE=<the real zip, or a sparse copy with its first and last pieces> checks it against the installer's list.
#[test]
fn finds_every_file_of_the_real_archive() {
    let Some(archive) = std::env::var_os("GTA5_ARCHIVE") else { return };
    let home = std::env::temp_dir().join(format!("gta5-real-archive-{}", std::process::id()));
    fs::create_dir_all(home.join("data")).unwrap();
    std::os::unix::fs::symlink(archive, home.join(ARCHIVE_NAME)).unwrap();
    let list = fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../../installer/manifest.json")).unwrap();
    let field = |line: &str, key: &str| line.split_once(key).map(|(_, rest)| rest.trim_start_matches([':', ' ', '"']).split(['"', ',', '}']).next().unwrap().trim().to_owned());
    let files: Vec<_> = list.split('{').filter_map(|line| {
        let path = field(line, "\"path\"")?;
        let size = field(line, "\"bytes\"")?.parse().unwrap();
        Some(ManifestFile::new(path.strip_prefix("data/")?, size, 0))
    }).collect();
    assert_eq!(files.len(), 5815);
    let mut assets = AssetStore::new(home.join("data"), Manifest::new("/game/", "1", files.clone()).unwrap()).unwrap();
    // The sparse copy has no local headers: "damaged file header" proves the entry was found with the right size.
    let missing: Vec<_> = files.iter().filter(|file| file.size > 0).filter_map(|file| {
        let error = assets.read_page(&file.path, 0, &mut [0; 16]).err()?.to_string();
        (!error.contains("damaged file header")).then_some((file.path.clone(), error))
    }).collect();
    fs::remove_dir_all(&home).unwrap();
    assert!(missing.is_empty(), "{} missing, first {:?}", missing.len(), missing.first());
}
