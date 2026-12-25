// A token's claims are not a scope: nothing has been loaded or checked yet.
use assay_gateway::auth::Identity;
use assay_gateway::store::{IndexRef, Vectors};

fn search(vectors: &Vectors, who: &Identity, index: &IndexRef) {
    let _ = vectors.scoped(who, index, 0);
}

fn main() {}
