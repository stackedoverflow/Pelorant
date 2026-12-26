use pelorant_gateway::store::Scoped;

async fn bypass(search: &Scoped<'_>) {
    let _ = search.get("a-point-id").await;
    let _ = search.dense(Vec::new(), 10, 64, "my own filter").await;
}

fn main() {}
