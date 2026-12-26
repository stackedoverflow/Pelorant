// Only the verifier may make a scope.
use pelorant_gateway::auth::VerifiedScope;

fn main() {
    let org_id = uuid::Uuid::nil();
    let _ = VerifiedScope {
        org_id,
        user_id: org_id,
        domain_id: org_id,
        groups: vec![org_id],
        tombstones: Vec::new(),
        tombstone_version: 0,
        may_name_release: true,
        local_models_only: false,
    };
}
