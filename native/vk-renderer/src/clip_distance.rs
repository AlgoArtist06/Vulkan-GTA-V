//! naga writes a vertex shader's `@builtin(clip_distances)` output with one `OpStore` of the whole
//! array to the `ClipDistance` variable. Adreno 840 (compiler E031.50) fails to link such a shader
//! ("Failed to link shaders", VK_ERROR_UNKNOWN), and SPIRV-Cross (MoltenVK) emits Metal that does
//! not compile. `split_stores` rewrites each of those stores as one `OpStore` per element through
//! `OpAccessChain`, which both accept.

use std::collections::HashMap;

const OP_TYPE_INT: u32 = 21;
const OP_TYPE_ARRAY: u32 = 28;
const OP_TYPE_POINTER: u32 = 32;
const OP_CONSTANT: u32 = 43;
const OP_FUNCTION: u32 = 54;
const OP_VARIABLE: u32 = 59;
const OP_STORE: u32 = 62;
const OP_ACCESS_CHAIN: u32 = 65;
const OP_DECORATE: u32 = 71;
const OP_COMPOSITE_EXTRACT: u32 = 81;
const DECORATION_BUILT_IN: u32 = 11;
const BUILT_IN_CLIP_DISTANCE: u32 = 3;
const STORAGE_OUTPUT: u32 = 3;
const HEADER: usize = 5;

fn instruction(out: &mut Vec<u32>, op: u32, operands: &[u32]) {
    out.push(((operands.len() as u32 + 1) << 16) | op);
    out.extend_from_slice(operands);
}

/// (offset, opcode, operands) of every instruction after the header.
fn instructions(words: &[u32]) -> impl Iterator<Item = (usize, u32, &[u32])> {
    let mut offset = HEADER;
    std::iter::from_fn(move || {
        let first = *words.get(offset)?;
        let count = (first >> 16) as usize;
        let at = offset;
        offset += count.max(1);
        Some((at, first & 0xffff, words.get(at + 1..at + count)?))
    })
}

/// The module with every whole-array store to a `ClipDistance` output split per element. A module
/// without such a store is returned unchanged.
pub fn split_stores(words: &[u32]) -> Vec<u32> {
    let (mut clip_ids, mut variables, mut pointers, mut arrays, mut constants) = (Vec::new(), HashMap::new(), HashMap::new(), HashMap::new(), HashMap::new());
    let (mut uint, mut first_function) = (None, None);
    for (offset, op, operands) in instructions(words) {
        match (op, operands) {
            (OP_DECORATE, [id, DECORATION_BUILT_IN, BUILT_IN_CLIP_DISTANCE]) => clip_ids.push(*id),
            (OP_VARIABLE, [ty, id, STORAGE_OUTPUT, ..]) => { variables.insert(*id, *ty); }
            (OP_TYPE_POINTER, [id, storage, pointee]) => { pointers.insert(*id, (*storage, *pointee)); }
            (OP_TYPE_ARRAY, [id, element, length]) => { arrays.insert(*id, (*element, *length)); }
            (OP_TYPE_INT, [id, 32, 0]) => uint = uint.or(Some(*id)),
            (OP_CONSTANT, [ty, id, value]) => { constants.insert(*id, (*ty, *value)); }
            (OP_FUNCTION, _) => { first_function = Some(offset); break; }
            _ => {}
        }
    }
    // Each ClipDistance output variable: its element type and length.
    let targets: HashMap<u32, (u32, u32)> = clip_ids.iter().filter_map(|id| {
        let (storage, pointee) = *pointers.get(variables.get(id)?)?;
        let (element, length) = *arrays.get(&pointee)?;
        (storage == STORAGE_OUTPUT).then_some((*id, (element, constants.get(&length)?.1)))
    }).collect();
    let Some(first_function) = first_function else { return words.to_vec() };
    let stores = |(_, op, operands): &(usize, u32, &[u32])| *op == OP_STORE && targets.contains_key(&operands[0]);
    if !instructions(words).skip_while(|(offset, ..)| *offset < first_function).any(|i| stores(&i)) { return words.to_vec(); }

    let mut bound = words[3];
    let mut next = || { bound += 1; bound - 1 };
    let mut declarations = Vec::new();
    let uint = uint.unwrap_or_else(|| { let id = next(); instruction(&mut declarations, OP_TYPE_INT, &[id, 32, 0]); id });
    // Per target: the element pointer type and the index constants.
    let mut access: HashMap<u32, (u32, u32, Vec<u32>)> = HashMap::new();
    for (&variable, &(element, length)) in &targets {
        let pointer = pointers.iter().find(|(_, (storage, pointee))| *storage == STORAGE_OUTPUT && *pointee == element).map(|(id, _)| *id)
            .unwrap_or_else(|| { let id = next(); instruction(&mut declarations, OP_TYPE_POINTER, &[id, STORAGE_OUTPUT, element]); pointers.insert(id, (STORAGE_OUTPUT, element)); id });
        let indices = (0..length).map(|value| {
            constants.iter().find(|(_, (ty, v))| *ty == uint && *v == value).map(|(id, _)| *id)
                .unwrap_or_else(|| { let id = next(); instruction(&mut declarations, OP_CONSTANT, &[uint, id, value]); constants.insert(id, (uint, value)); id })
        }).collect();
        access.insert(variable, (element, pointer, indices));
    }

    let mut out = Vec::with_capacity(words.len() + declarations.len() + 64);
    out.extend_from_slice(&words[..HEADER]);
    for instr @ (offset, _, operands) in instructions(words) {
        if offset == first_function { out.extend_from_slice(&declarations); }
        if offset > first_function && stores(&instr) {
            let (element, pointer, indices) = &access[&operands[0]];
            for (index, constant) in indices.iter().enumerate() {
                let (value, target) = (next(), next());
                instruction(&mut out, OP_COMPOSITE_EXTRACT, &[*element, value, operands[1], index as u32]);
                instruction(&mut out, OP_ACCESS_CHAIN, &[*pointer, target, operands[0], *constant]);
                instruction(&mut out, OP_STORE, &[target, value]);
            }
        } else {
            out.push(words[offset]);
            out.extend_from_slice(operands);
        }
    }
    out[3] = bound;
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    const VERTEX: &str = "
enable clip_distances;
struct VsOut { @builtin(position) pos: vec4<f32>, @builtin(clip_distances) clip: array<f32, 4>, @location(0) uv: vec4<f32> }
@vertex fn main(@location(0) v: vec4<f32>) -> VsOut {
  if (v.x > 0.0) { return VsOut(v, array<f32, 4>(v.x, v.y, v.z, v.w), v); }
  return VsOut(v.wzyx, array<f32, 4>(1.0, 2.0, 3.0, 4.0), v);
}";

    fn clip_variable(words: &[u32]) -> u32 {
        instructions(words).find_map(|(_, op, operands)| match (op, operands) {
            (OP_DECORATE, [id, DECORATION_BUILT_IN, BUILT_IN_CLIP_DISTANCE]) => Some(*id), _ => None }).unwrap()
    }

    fn stores_to(words: &[u32], target: u32) -> usize {
        instructions(words).filter(|(_, op, operands)| *op == OP_STORE && operands[0] == target).count()
    }

    #[test]
    fn vertex_shaders_write_clip_distances_per_element() {
        let words = crate::gpu::compile_spirv(VERTEX, 0, None).unwrap();
        let clip = clip_variable(&words);
        assert_eq!(stores_to(&words, clip), 0, "no store writes the whole array");
        let access_chains = instructions(&words).filter(|(_, op, operands)| *op == OP_ACCESS_CHAIN && operands[2] == clip).count();
        assert_eq!(access_chains, 8, "one access chain per element at each of the two returns");
        assert_eq!(split_stores(&words), words, "splitting again changes nothing");
    }

    #[test]
    fn module_without_clip_distance_is_unchanged() {
        let words = crate::gpu::compile_spirv("@vertex fn main(@location(0) v: vec4<f32>) -> @builtin(position) vec4<f32> { return v; }", 0, None).unwrap();
        assert_eq!(split_stores(&words), words);
    }
}
