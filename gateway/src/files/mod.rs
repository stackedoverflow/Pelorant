//! Encrypted files in S3-compatible storage (`contracts/scope.md`, Files).
//!
//! The only code that talks to object storage. Requests are signed by `rusty-s3` and sent with
//! the same HTTP client the gateway already uses.

use std::time::Duration;

use aws_lc_rs::aead::{AES_256_GCM, Aad, NONCE_LEN, Nonce, RandomizedNonceKey};
use rusty_s3::{Bucket, Credentials, S3Action, UrlStyle};

const MAGIC: &[u8; 4] = b"ASY1";
const SIGNED_FOR: Duration = Duration::from_secs(60);

#[derive(Debug, PartialEq, Eq)]
pub enum FileError {
    Settings,
    Key,
    Storage,
}

/// An organisation's data key, unwrapped. It never leaves this module.
pub struct DataKey(RandomizedNonceKey);

pub struct Files {
    bucket: Bucket,
    credentials: Credentials,
    http: reqwest::Client,
    master: RandomizedNonceKey,
}

fn gcm(key: &[u8]) -> Result<RandomizedNonceKey, FileError> {
    RandomizedNonceKey::new(&AES_256_GCM, key).map_err(|_| FileError::Key)
}

fn seal(key: &RandomizedNonceKey, aad: &str, plain: &[u8]) -> Result<Vec<u8>, FileError> {
    let mut sealed = plain.to_vec();
    let nonce = key
        .seal_in_place_append_tag(Aad::from(aad.as_bytes()), &mut sealed)
        .map_err(|_| FileError::Key)?;
    let mut out = nonce.as_ref().to_vec();
    out.append(&mut sealed);
    Ok(out)
}

fn open(key: &RandomizedNonceKey, aad: &str, sealed: &[u8]) -> Result<Vec<u8>, FileError> {
    let (nonce, body) = sealed.split_at_checked(NONCE_LEN).ok_or(FileError::Key)?;
    let nonce = Nonce::try_assume_unique_for_key(nonce).map_err(|_| FileError::Key)?;
    let mut body = body.to_vec();
    let plain = key
        .open_in_place(nonce, Aad::from(aad.as_bytes()), &mut body)
        .map_err(|_| FileError::Key)?;
    Ok(plain.to_vec())
}

/// `org/<org_id>/<kind>/<sha256 of plain bytes>`.
pub fn object_key(org_id: &str, kind: &str, sha256: &str) -> String {
    format!("org/{org_id}/{kind}/{sha256}")
}

impl Files {
    pub fn new(
        url: &str,
        bucket: &str,
        access: &str,
        secret: &str,
        master_key: &[u8],
    ) -> Result<Self, FileError> {
        let url = url.parse().map_err(|_| FileError::Settings)?;
        let bucket = Bucket::new(url, UrlStyle::Path, bucket.to_owned(), "us-east-1")
            .map_err(|_| FileError::Settings)?;
        Ok(Self {
            bucket,
            credentials: Credentials::new(access, secret),
            http: reqwest::Client::builder()
                .timeout(Duration::from_secs(10))
                .build()
                .map_err(|_| FileError::Settings)?,
            master: gcm(master_key)?,
        })
    }

    /// The stored form is nonce, ciphertext, tag, with the organisation ID as associated data.
    pub fn data_key(&self, org_id: &str, wrapped: &[u8]) -> Result<DataKey, FileError> {
        Ok(DataKey(gcm(&open(&self.master, org_id, wrapped)?)?))
    }

    /// Wraps a new data key, as the platform does when it creates an organisation.
    pub fn wrap_data_key(&self, org_id: &str, key: &[u8; 32]) -> Result<Vec<u8>, FileError> {
        seal(&self.master, org_id, key)
    }

    pub async fn put(&self, key: &DataKey, object: &str, plain: &[u8]) -> Result<(), FileError> {
        let mut body = MAGIC.to_vec();
        body.append(&mut seal(&key.0, object, plain)?);
        let url = self
            .bucket
            .put_object(Some(&self.credentials), object)
            .sign(SIGNED_FOR);
        let sent = self.http.put(url).body(body).send().await;
        match sent {
            Ok(r) if r.status().is_success() => Ok(()),
            _ => Err(FileError::Storage),
        }
    }

    pub async fn get(&self, key: &DataKey, object: &str) -> Result<Vec<u8>, FileError> {
        let url = self
            .bucket
            .get_object(Some(&self.credentials), object)
            .sign(SIGNED_FOR);
        let response = self.http.get(url).send().await;
        let response = response
            .and_then(reqwest::Response::error_for_status)
            .map_err(|_| FileError::Storage)?;
        let body = response.bytes().await.map_err(|_| FileError::Storage)?;
        let sealed = body.strip_prefix(MAGIC).ok_or(FileError::Storage)?;
        open(&key.0, object, sealed)
    }

    pub async fn delete(&self, object: &str) -> Result<(), FileError> {
        let url = self
            .bucket
            .delete_object(Some(&self.credentials), object)
            .sign(SIGNED_FOR);
        match self.http.delete(url).send().await {
            Ok(r) if r.status().is_success() => Ok(()),
            _ => Err(FileError::Storage),
        }
    }

    /// For local set-up and tests; an existing bucket is fine.
    pub async fn create_bucket(&self) -> Result<(), FileError> {
        let url = self
            .bucket
            .create_bucket(&self.credentials)
            .sign(SIGNED_FOR);
        match self.http.put(url).send().await {
            Ok(r) if r.status().is_success() || r.status().as_u16() == 409 => Ok(()),
            _ => Err(FileError::Storage),
        }
    }

    pub async fn delete_bucket(&self) -> Result<(), FileError> {
        let url = self
            .bucket
            .delete_bucket(&self.credentials)
            .sign(SIGNED_FOR);
        match self.http.delete(url).send().await {
            Ok(r) if r.status().is_success() => Ok(()),
            _ => Err(FileError::Storage),
        }
    }
}
