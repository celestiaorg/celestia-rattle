use consensus::{TimeoutInfo, ticker::TimeoutTicker};
use ctypes::{Time, proto::consensus as pb};
use prost::Message;
use std::io::Write;
#[derive(Message)]
struct History {
    #[prost(message, repeated, tag = "1")]
    items: Vec<Event>,
}
#[derive(Message)]
struct Event {
    #[prost(message, required, tag = "1")]
    time: Stamp,
    #[prost(bytes, optional, tag = "2")]
    schedule: Option<Vec<u8>>,
}
#[derive(Message)]
struct Stamp {
    #[prost(int64, tag = "1")]
    seconds: i64,
    #[prost(int32, tag = "2")]
    nanos: i32,
}
#[derive(Message)]
struct Report {
    #[prost(message, repeated, tag = "1")]
    steps: Vec<Step>,
}
#[derive(Message)]
struct Step {
    #[prost(message, optional, tag = "1")]
    fired: Option<pb::TimeoutInfo>,
    #[prost(bool, tag = "2")]
    invalid: bool,
    #[prost(bytes, optional, tag = "3")]
    deadline: Option<Vec<u8>>,
}
pub fn run(mut data: &[u8]) {
    let mut out = std::io::stdout().lock();
    while !data.is_empty() {
        let mut ticker = TimeoutTicker::default();
        let mut steps = vec![];
        for e in History::decode_length_delimited(&mut data).unwrap().items {
            let now = Time::from_unix(e.time.seconds, e.time.nanos);
            let mut s = Step::default();
            match e.schedule {
                Some(t) => {
                    if let Some(ti) = pb::TimeoutInfo::decode(&t[..])
                        .ok()
                        .and_then(|p| TimeoutInfo::from_proto(&p))
                    {
                        ticker.schedule(ti, now)
                    } else {
                        s.invalid = true
                    }
                }
                None => s.fired = ticker.poll(now).map(|ti| ti.to_proto()),
            }
            s.deadline = ticker.deadline().map(|d| d.to_proto().encode_to_vec());
            steps.push(s);
        }
        out.write_all(&Report { steps }.encode_length_delimited_to_vec())
            .unwrap();
    }
}
