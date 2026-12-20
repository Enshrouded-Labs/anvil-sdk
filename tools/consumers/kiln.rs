//! Compile as an example of the pinned kiln-manage crate to use its actual
//! index, selection and ZIP readers. No installation or network access.
use kiln_manage::buildpacks::{check_zip, choose, parse_index};
use serde_json::{Value, json};
use std::{env, fs, path::PathBuf};

fn main() {
    let dir = PathBuf::from(env::args_os().nth(1).expect("missing staging directory"));
    let bytes = fs::read(dir.join("index.json")).expect("read test index");
    let (index, rejected) = parse_index(&bytes).expect("parse Kiln index");
    assert!(rejected.is_empty(), "Kiln refused entries: {rejected:?}");
    let mut profiles = Vec::new();
    for (i, entry) in index.iter().enumerate() {
        let [(side, sha)] = entry.builds.as_slice() else {
            panic!("expected one build per pack: {}", entry.id);
        };
        let version = "0.2.0-dev.33.18";
        let selected = choose(&index, side, sha, version).expect("no matching pack");
        assert_eq!(selected.id, entry.id);
        let other = if side == "client" { "server" } else { "client" };
        assert!(choose(&index, other, sha, version).is_none());
        assert!(choose(&index, side, sha, "0.2.0-dev.33.17").is_none());

        let mut data = fs::read(dir.join(format!("{i}.zip"))).expect("read candidate");
        let files = check_zip(selected, &data).expect("Kiln refused the ZIP");
        let read = |path: &str| {
            let (_, file) = files
                .iter()
                .find(|(name, _)| name == path)
                .unwrap_or_else(|| panic!("{} is missing {path}", entry.id));
            assert_eq!(
                *file,
                fs::read(path).expect("read Anvil input"),
                "drift: {path}"
            );
            serde_json::from_slice::<Value>(file).expect("read checked data")
        };
        let record = read(&format!("sigdb/builds/{side}/{sha}.json"));
        let build = record["steam_build"].as_u64().expect("Steam build");
        let profile = read(&format!("sigdb/engine/{side}/{build}.json"));
        assert_eq!(record["verified"], true);
        assert_eq!(profile["image"]["sha256"], sha.as_str());
        profiles.push(json!({"side": side, "build": build, "profile": profile}));

        data.pop();
        assert!(
            check_zip(selected, &data).is_err(),
            "truncated ZIP accepted"
        );
    }
    assert!(!profiles.is_empty());
    println!("{}", Value::Array(profiles));
}
