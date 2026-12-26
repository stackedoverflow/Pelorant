//! Requests per minute for one person and for one organisation, in this process's memory.
//!
//! Each key holds one moment: when it would be free again if requests came exactly at the
//! allowed rate. That allows a burst of one minute's worth and needs no refill timer.

use std::collections::HashMap;
use std::sync::{Mutex, PoisonError};
use std::time::Duration;

use tokio::time::Instant;
use uuid::Uuid;

const WINDOW: Duration = Duration::from_secs(60);
/// Above this many keys, the ones that are free again are forgotten: they say nothing.
const PRUNE_ABOVE: usize = 10_000;

pub struct Limits {
    user: Duration,
    org: Duration,
    free_at: Mutex<HashMap<(Uuid, Option<Uuid>), Instant>>,
}

impl Limits {
    pub fn new(user_per_minute: u32, org_per_minute: u32) -> Result<Self, String> {
        let apart = |n: u32| {
            WINDOW
                .checked_div(n)
                .ok_or_else(|| "a request limit must be at least 1 a minute".to_owned())
        };
        Ok(Self {
            user: apart(user_per_minute)?,
            org: apart(org_per_minute)?,
            free_at: Mutex::default(),
        })
    }

    /// Counts one request, or says how long to wait. A refused request counts against neither.
    pub fn take(&self, org: Uuid, user: Uuid) -> Result<(), Duration> {
        self.take_at(org, user, Instant::now())
    }

    fn take_at(&self, org: Uuid, user: Uuid, now: Instant) -> Result<(), Duration> {
        let mut map = self.free_at.lock().unwrap_or_else(PoisonError::into_inner);
        if map.len() > PRUNE_ABOVE {
            map.retain(|_, at| *at > now);
        }
        let keys = [((org, Some(user)), self.user), ((org, None), self.org)];
        let mut next = [now; 2];
        let mut wait = Duration::ZERO;
        for (slot, (key, apart)) in next.iter_mut().zip(keys) {
            let free = map.get(&key).copied().unwrap_or(now).max(now);
            wait = wait.max((free - now).saturating_sub(WINDOW - apart));
            *slot = free + apart;
        }
        if !wait.is_zero() {
            return Err(wait);
        }
        for (slot, (key, _)) in next.into_iter().zip(keys) {
            map.insert(key, slot);
        }
        Ok(())
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used)]
mod tests {
    use super::*;

    #[test]
    fn a_minute_of_requests_may_burst_and_then_they_come_at_the_rate() {
        let limits = Limits::new(3, 5).unwrap();
        let (org, a, b) = (Uuid::from_u128(1), Uuid::from_u128(2), Uuid::from_u128(3));
        let t0 = Instant::now();
        let at = |s| t0 + Duration::from_secs(s);
        for _ in 0..3 {
            assert_eq!(limits.take_at(org, a, at(0)), Ok(()));
        }
        assert_eq!(limits.take_at(org, a, at(0)), Err(Duration::from_secs(20)));
        assert_eq!(limits.take_at(org, a, at(19)), Err(Duration::from_secs(1)));
        // Another person still has their own allowance, until the organisation's is used.
        // Refusals used none of it: three of five are gone.
        assert_eq!(limits.take_at(org, b, at(0)), Ok(()));
        assert_eq!(limits.take_at(org, b, at(0)), Ok(()));
        assert_eq!(limits.take_at(org, b, at(0)), Err(Duration::from_secs(12)));
        // The same person's ID in another organisation is not affected.
        assert_eq!(limits.take_at(Uuid::from_u128(9), a, at(0)), Ok(()));
        assert_eq!(limits.take_at(org, a, at(20)), Ok(()));
        assert!(Limits::new(0, 1).is_err());
    }
}
