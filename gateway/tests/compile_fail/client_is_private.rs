// The engine client can't be reached around the scoped wrapper.
use assay_gateway::store::Vectors;

fn bypass(vectors: &Vectors) {
    let _ = &vectors.client;
}

fn main() {}
