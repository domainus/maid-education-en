use chacha20poly1305::{aead::Aead, KeyInit, XChaCha20Poly1305, XNonce};
use flate2::{write::ZlibEncoder, Compression};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use xp3_brute::decoder::psb::decode_psb_with_key;
use xp3_brute::decoder::tlg::{decode_tlg, export_decoded_tlg, TlgExportFormat, TlgExportOptions};
use xp3_brute::encoder::psb::{rebuild_psb_from_transforms, PsbRebuildInput};
use xp3_brute::encoder::tlg::{encode_tlg_image_file, TlgEncodeOptions};
use xp3_brute::hxv4::{hxv4_filename_hash, hxv4_path_hash};
use xp3_brute::krkr_exe::recover_hxv4_keys_from_exe;
use xp3_brute::xp3::{adler32, hxv4_fake_name, Archive};
use xp3_brute::xp3_meta::{
    PsbResourceBlobTransformMeta, PsbRootJsonTransformMeta, PsbSourceMeta,
};

fn write_hx_bytes(out: &mut Vec<u8>, bytes: &[u8]) {
    out.push(0x03);
    out.extend_from_slice(&(bytes.len() as i32).to_be_bytes());
    out.extend_from_slice(bytes);
}

fn write_hx_int(out: &mut Vec<u8>, val: i64) {
    out.push(0x04);
    out.extend_from_slice(&val.to_be_bytes());
}

fn write_hx_array_hdr(out: &mut Vec<u8>, count: usize) {
    out.push(0x81);
    out.extend_from_slice(&(count as i32).to_be_bytes());
}

fn path_hash_le(path: &str) -> [u8; 8] {
    // maid01.exe stores the SipHash-2-4 u64 path hash in little-endian byte order.
    let mut h = hxv4_path_hash(path);
    h.reverse();
    h
}

fn zlib_compress(data: &[u8]) -> Vec<u8> {
    let mut enc = ZlibEncoder::new(Vec::new(), Compression::best());
    enc.write_all(data).unwrap();
    enc.finish().unwrap()
}

fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    let digest = hasher.finalize();
    digest.iter().map(|b| format!("{b:02x}")).collect()
}

fn collect_files(root: &Path, cur: &Path, out: &mut Vec<(String, String, PathBuf)>) {
    let mut entries: Vec<_> = fs::read_dir(cur).unwrap().filter_map(|e| e.ok()).collect();
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        let p = entry.path();
        if p.is_dir() {
            collect_files(root, &p, out);
        } else if p.is_file() {
            let rel = p.strip_prefix(root).unwrap();
            let rel_str = rel.to_string_lossy().replace('\\', "/");
            let (dir, name) = match rel_str.rsplit_once('/') {
                Some((d, n)) => (format!("{}/", d.to_lowercase()), n.to_lowercase()),
                None => (String::new(), rel_str.to_lowercase()),
            };
            out.push((dir, name, p));
        }
    }
}

fn cmd_rebuild_psb(args: &[String]) {
    if args.len() != 3 {
        eprintln!("Usage: maid-patch-pack rebuild-psb <source.bin> <edited.bin.json> <output.scn>");
        std::process::exit(1);
    }
    let source_bin = Path::new(&args[0]);
    let edited_json = Path::new(&args[1]);
    let output_scn = Path::new(&args[2]);

    // Stage source_bin and edited_json into a small temp root so rebuild_psb_from_transforms
    // stays sandboxed to safe relative paths without touching extracted/data.
    let tmp_dir = output_scn
        .parent()
        .unwrap_or_else(|| Path::new("."))
        .join(format!(".psb_tmp_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp_dir);
    fs::create_dir_all(&tmp_dir).expect("create psb tmp dir");

    let src_bytes = fs::read(source_bin).expect("read source psb");
    let src_hash = sha256_hex(&src_bytes);
    let src_len = src_bytes.len();
    fs::write(tmp_dir.join("source.bin"), &src_bytes).expect("stage source.bin");
    fs::copy(edited_json, tmp_dir.join("edited.bin.json")).expect("stage edited.bin.json");

    let source_meta = PsbSourceMeta {
        source_binary_path: "source.bin".to_string(),
        source_size: src_len,
        source_sha256: src_hash.clone(),
        normalized_size: src_len,
        normalized_sha256: src_hash,
        wrapper: "raw-psb".to_string(),
        psb_version: 3,
        encrypted_input: false,
        emote_key_hex: None,
    };
    let root_meta = PsbRootJsonTransformMeta {
        source: source_meta.clone(),
        output_path: "edited.bin.json".to_string(),
        output_sha256: None,
        schema: "krkr-xp3-brute/psb-root-v1".to_string(),
        source_binary_retained: true,
    };
    let input = PsbRebuildInput {
        source: &source_meta,
        root_json: Some(&root_meta),
        textures: Vec::new(),
        raw_blobs: Vec::new(),
        emote_key: None,
        allow_lossy: false,
    };

    let rebuilt = rebuild_psb_from_transforms(&tmp_dir, input).expect("rebuild psb");
    let _ = fs::remove_dir_all(&tmp_dir);

    if let Some(parent) = output_scn.parent() {
        fs::create_dir_all(parent).ok();
    }
    fs::write(output_scn, &rebuilt).expect("write output psb");
}

fn cmd_pack_hxv4(args: &[String]) {
    if args.len() != 4 {
        eprintln!(
            "Usage: maid-patch-pack pack-hxv4 <maid01.exe> <data.xp3> <staging_dir> <output.xp3>"
        );
        std::process::exit(1);
    }
    let exe_path = Path::new(&args[0]);
    let data_xp3 = Path::new(&args[1]);
    let input_dir = Path::new(&args[2]);
    let output_xp3 = Path::new(&args[3]);

    let archive = Archive::open(data_xp3).expect("open data.xp3");
    let blob = archive.hxv4_special_index_bytes().expect("hxv4 special bytes");
    let flags = archive.hxv4.as_ref().map(|hx| hx.kind).unwrap_or(0);
    let rec = recover_hxv4_keys_from_exe(exe_path, blob, flags).expect("recover hxv4 keys");
    let filter_mgr = &rec.native_filter;

    let mut files = Vec::new();
    collect_files(input_dir, input_dir, &mut files);
    assert!(!files.is_empty(), "no input files found in {}", input_dir.display());

    let mut xp3: Vec<u8> = Vec::new();
    xp3.extend_from_slice(b"XP3\r\n \n\x1a\x8b\x67\x01");
    xp3.extend_from_slice(&0x17u64.to_le_bytes());
    xp3.extend_from_slice(&1u32.to_le_bytes());
    xp3.push(0x80);
    xp3.extend_from_slice(&0u64.to_le_bytes());
    let index_offset_pos = xp3.len();
    xp3.extend_from_slice(&0u64.to_le_bytes());

    let mut by_dir: BTreeMap<[u8; 8], Vec<([u8; 32], u64, u64)>> = BTreeMap::new();
    let mut file_chunks: Vec<Vec<u8>> = Vec::new();

    let mut next_id: u64 = 1;
    let mut total_orig: u64 = 0;
    let mut total_comp: u64 = 0;

    for (dir, name, path) in &files {
        let plain = fs::read(path).expect("read input file");
        let orig_size = plain.len() as u64;
        let orig_adler = adler32(&plain);

        let id = next_id;
        next_id += 1;
        let entry_key: u64 = 0x9e37_79b9_7f4a_7c15u64
            .wrapping_mul(id)
            .wrapping_add(0x1234_5678_9abc_def0);
        let local_flag: u16 = 0;
        let packed: u64 = id;

        let mut enc = plain.clone();
        filter_mgr.apply_entry(entry_key, local_flag, 0, &mut enc);

        let comp = zlib_compress(&enc);
        let seg_off = xp3.len() as u64;
        let comp_size = comp.len() as u64;
        xp3.extend_from_slice(&comp);

        total_orig += orig_size;
        total_comp += comp_size;

        let fake_name = hxv4_fake_name(id);
        let fake_utf16: Vec<u8> = fake_name
            .encode_utf16()
            .flat_map(|w| w.to_le_bytes())
            .collect();
        let mut info_body = Vec::new();
        info_body.extend_from_slice(&0x8000_0000u32.to_le_bytes());
        info_body.extend_from_slice(&orig_size.to_le_bytes());
        info_body.extend_from_slice(&comp_size.to_le_bytes());
        info_body.extend_from_slice(&((fake_utf16.len() / 2) as u16).to_le_bytes());
        info_body.extend_from_slice(&fake_utf16);

        let mut segm_body = Vec::new();
        segm_body.extend_from_slice(&1u32.to_le_bytes());
        segm_body.extend_from_slice(&seg_off.to_le_bytes());
        segm_body.extend_from_slice(&orig_size.to_le_bytes());
        segm_body.extend_from_slice(&comp_size.to_le_bytes());

        let mut adlr_body = Vec::new();
        adlr_body.extend_from_slice(&orig_adler.to_le_bytes());

        let mut fbody = Vec::new();
        for (tag, sub) in [(b"info", &info_body), (b"segm", &segm_body), (b"adlr", &adlr_body)] {
            fbody.extend_from_slice(tag);
            fbody.extend_from_slice(&(sub.len() as u64).to_le_bytes());
            fbody.extend_from_slice(sub);
        }
        let mut fchunk = Vec::new();
        fchunk.extend_from_slice(b"File");
        fchunk.extend_from_slice(&(fbody.len() as u64).to_le_bytes());
        fchunk.extend_from_slice(&fbody);
        file_chunks.push(fchunk);

        let ph = path_hash_le(dir);
        let nh = hxv4_filename_hash(name);
        by_dir.entry(ph).or_default().push((nh, packed, entry_key));
    }

    let mut hx_raw = Vec::new();
    write_hx_array_hdr(&mut hx_raw, by_dir.len() * 2);
    for (ph, entries) in &by_dir {
        write_hx_bytes(&mut hx_raw, ph);
        write_hx_array_hdr(&mut hx_raw, entries.len() * 2);
        for (nh, packed, entry_key) in entries {
            write_hx_bytes(&mut hx_raw, nh);
            write_hx_array_hdr(&mut hx_raw, 2);
            write_hx_int(&mut hx_raw, *packed as i64);
            write_hx_int(&mut hx_raw, *entry_key as i64);
        }
    }

    let mut sp_plain = Vec::new();
    sp_plain.extend_from_slice(&(hx_raw.len() as u32).to_le_bytes());
    sp_plain.extend_from_slice(&zlib_compress(&hx_raw));

    let cipher = XChaCha20Poly1305::new_from_slice(&rec.key).unwrap();
    let sealed = cipher
        .encrypt(XNonce::from_slice(&rec.nonce0), sp_plain.as_ref())
        .unwrap();
    let ct_len = sealed.len() - 16;
    let mut sp_stored = Vec::with_capacity(sealed.len());
    sp_stored.extend_from_slice(&sealed[ct_len..]);
    sp_stored.extend_from_slice(&sealed[..ct_len]);

    let sp_offset = xp3.len() as u64;
    let sp_size = sp_stored.len() as u32;
    xp3.extend_from_slice(&sp_stored);

    let mut idx_raw = Vec::new();
    idx_raw.extend_from_slice(b"Hxv4");
    idx_raw.extend_from_slice(&14u64.to_le_bytes());
    idx_raw.extend_from_slice(&sp_offset.to_le_bytes());
    idx_raw.extend_from_slice(&sp_size.to_le_bytes());
    idx_raw.extend_from_slice(&0u16.to_le_bytes());
    for fc in file_chunks {
        idx_raw.extend_from_slice(&fc);
    }

    let idx_comp = zlib_compress(&idx_raw);
    let idx_offset = xp3.len() as u64;
    xp3[index_offset_pos..index_offset_pos + 8].copy_from_slice(&idx_offset.to_le_bytes());
    xp3.push(1);
    xp3.extend_from_slice(&(idx_comp.len() as u64).to_le_bytes());
    xp3.extend_from_slice(&(idx_raw.len() as u64).to_le_bytes());
    xp3.extend_from_slice(&idx_comp);

    if let Some(parent) = output_xp3.parent() {
        fs::create_dir_all(parent).ok();
    }
    fs::write(output_xp3, &xp3).expect("write output xp3");
    println!(
        "Packed {} ({} bytes, {} files, raw={} bytes, comp={} bytes)",
        output_xp3.display(),
        xp3.len(),
        files.len(),
        total_orig,
        total_comp
    );
}

fn cmd_dump_pimg(args: &[String]) {
    if args.len() != 2 {
        eprintln!("Usage: maid-patch-pack dump-pimg <input.pimg> <out_dir>");
        std::process::exit(1);
    }
    let src_path = Path::new(&args[0]);
    let out_dir = Path::new(&args[1]);
    fs::create_dir_all(out_dir).expect("create out_dir");

    let bytes = fs::read(src_path).expect("read pimg");
    let decoded = decode_psb_with_key(&bytes, None)
        .expect("decode psb")
        .expect("not a psb file");
    let mut exported = 0usize;
    let opts = TlgExportOptions {
        format: TlgExportFormat::Png,
        jpeg_quality: 95,
    };
    for idx in 0..decoded.psb.resources.len() {
        let Some(res_bytes) = decoded.psb.resource_bytes(&decoded.normalized, idx) else {
            continue;
        };
        if let Ok(tlg) = decode_tlg(res_bytes) {
            let out_png = out_dir.join(format!("res_{idx:03}.png"));
            export_decoded_tlg(&tlg, &out_png, opts).expect("export png");
            exported += 1;
        }
    }
    println!(
        "Dumped {exported}/{} TLG resources from {} -> {}",
        decoded.psb.resources.len(),
        src_path.display(),
        out_dir.display()
    );
}

fn cmd_patch_pimg(args: &[String]) {
    if args.len() != 3 {
        eprintln!("Usage: maid-patch-pack patch-pimg <source.pimg> <replacements_dir> <output.pimg>");
        std::process::exit(1);
    }
    let source_pimg = Path::new(&args[0]);
    let repl_dir = Path::new(&args[1]);
    let output_pimg = Path::new(&args[2]);

    let tmp_dir = output_pimg
        .parent()
        .unwrap_or_else(|| Path::new("."))
        .join(format!(".pimg_tmp_{}", std::process::id()));
    let _ = fs::remove_dir_all(&tmp_dir);
    fs::create_dir_all(&tmp_dir).expect("create pimg tmp dir");

    let src_bytes = fs::read(source_pimg).expect("read source pimg");
    let src_hash = sha256_hex(&src_bytes);
    let src_len = src_bytes.len();
    fs::write(tmp_dir.join("source.pimg"), &src_bytes).expect("stage source.pimg");

    let source_meta = PsbSourceMeta {
        source_binary_path: "source.pimg".to_string(),
        source_size: src_len,
        source_sha256: src_hash.clone(),
        normalized_size: src_len,
        normalized_sha256: src_hash,
        wrapper: "raw-psb".to_string(),
        psb_version: 3,
        encrypted_input: false,
        emote_key_hex: None,
    };

    let mut blob_metas: Vec<PsbResourceBlobTransformMeta> = Vec::new();
    let mut entries: Vec<_> = fs::read_dir(repl_dir)
        .expect("read replacements_dir")
        .filter_map(|e| e.ok())
        .collect();
    entries.sort_by_key(|e| e.file_name());

    let tlg_opts = TlgEncodeOptions::default();
    for entry in entries {
        let p = entry.path();
        if p.extension().and_then(|s| s.to_str()) != Some("png") {
            continue;
        }
        let stem = p.file_stem().and_then(|s| s.to_str()).unwrap_or("");
        let idx_str = stem.strip_prefix("res_").unwrap_or(stem);
        let Ok(res_idx) = idx_str.parse::<u32>() else {
            continue;
        };
        let tlg_rel = format!("res_{res_idx:03}.tlg");
        let tlg_path = tmp_dir.join(&tlg_rel);
        encode_tlg_image_file(&p, &tlg_path, tlg_opts).expect("encode replacement tlg");
        let tlg_bytes = fs::read(&tlg_path).expect("read encoded tlg");
        blob_metas.push(PsbResourceBlobTransformMeta {
            source: source_meta.clone(),
            output_path: tlg_rel,
            source_binary_retained: true,
            resource_table: "resource".to_string(),
            resource_index: res_idx,
            blob_size: tlg_bytes.len(),
            blob_sha256: sha256_hex(&tlg_bytes),
            semantic_candidate: None,
            object_path: None,
            full_width: None,
            full_height: None,
            decode_error: None,
            palette_resource_table: None,
            palette_resource_index: None,
        });
    }

    let raw_refs: Vec<&PsbResourceBlobTransformMeta> = blob_metas.iter().collect();
    let input = PsbRebuildInput {
        source: &source_meta,
        root_json: None,
        textures: Vec::new(),
        raw_blobs: raw_refs,
        emote_key: None,
        allow_lossy: false,
    };

    let rebuilt = rebuild_psb_from_transforms(&tmp_dir, input).expect("rebuild pimg");
    let _ = fs::remove_dir_all(&tmp_dir);

    if let Some(parent) = output_pimg.parent() {
        fs::create_dir_all(parent).ok();
    }
    fs::write(output_pimg, &rebuilt).expect("write output pimg");
    println!(
        "Patched {} ({} textures replaced -> {} bytes)",
        output_pimg.display(),
        blob_metas.len(),
        rebuilt.len()
    );
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.len() < 2 {
        eprintln!("Usage: maid-patch-pack <rebuild-psb|pack-hxv4|dump-pimg|patch-pimg> ...");
        std::process::exit(1);
    }
    match args[1].as_str() {
        "rebuild-psb" => cmd_rebuild_psb(&args[2..]),
        "pack-hxv4" => cmd_pack_hxv4(&args[2..]),
        "dump-pimg" => cmd_dump_pimg(&args[2..]),
        "patch-pimg" => cmd_patch_pimg(&args[2..]),
        other => {
            eprintln!("Unknown subcommand: {other}");
            std::process::exit(1);
        }
    }
}
