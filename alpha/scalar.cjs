"use strict";
const spec = JSON.parse(require("node:fs").readFileSync(0,"utf8"));
const mod = new WebAssembly.Module(Buffer.from(spec.wasm,"base64"));
const exported = WebAssembly.Module.exports(mod);
if (WebAssembly.Module.imports(mod).length !== 0 ||
    exported.length !== 1 || exported[0].kind !== "function" || exported[0].name !== "f")
    throw Error("unexpected module interface");
const f = new WebAssembly.Instance(mod,{}).exports.f;
process.stdout.write(JSON.stringify(spec.cases.map(row=>f(...row))));
