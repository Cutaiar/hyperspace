//! A cloud averaged into cubes (`skeleton.voxels`).

use crate::V3;

pub struct Voxels {
    pub centroids: Vec<V3>,
    pub counts: Vec<f64>,
}

/// A cell's place in one number (`skeleton._keys`), wrapping as numpy's integers do.
fn key(p: V3, cell: f64) -> i64 {
    let [x, y, z] = p.map(|v| ((v / cell).floor() as i64).wrapping_add(1 << 20));
    (x << 42) | (y << 21) | z
}

/// The mean of the points in each occupied cell and how many there are, by the cells' keys. A
/// cell's points are added in the cloud's order, so the sums are numpy's to the last bit.
pub fn voxels(points: &[V3], cell: f64) -> Voxels {
    let mut order: Vec<(i64, usize)> = points.iter().enumerate().map(|(i, &p)| (key(p, cell), i)).collect();
    order.sort_unstable();
    let mut out = Voxels { centroids: Vec::new(), counts: Vec::new() };
    for same in order.chunk_by(|a, b| a.0 == b.0) {
        let mut sum = [0.0; 3];
        for &(_, i) in same {
            for (s, v) in sum.iter_mut().zip(points[i]) {
                *s += v;
            }
        }
        let n = same.len() as f64;
        out.centroids.push(sum.map(|s| s / n));
        out.counts.push(n);
    }
    out
}
