// A token's claims are not a scope: nothing has been loaded or checked yet.
use pelorant_gateway::auth::Identity;
use pelorant_gateway::store::{IndexRef, Vectors};

fn search(vectors: &Vectors, who: &Identity, index: &IndexRef) {
    let _ = vectors.scoped(who, index, 0);
}

fn main() {}
