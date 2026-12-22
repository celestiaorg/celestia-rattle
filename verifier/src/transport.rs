//! HTTP/2 transport only. The Rattle caller owns the application, method
//! dispatch, protobuf payloads and sequencing. One bounded queue connects
//! concurrent HTTP/2 requests to the synchronous Rattle event loop.
use axum::{
    Router,
    body::Body,
    extract::State,
    http::{Request, Response},
};
use prost::{
    Message,
    bytes::{Buf, BufMut, Bytes},
};
use std::{future::Future, pin::Pin, sync::Mutex, time::Duration};
use tokio::sync::{mpsc, oneshot};
use tonic::{
    Status,
    codec::{Codec, DecodeBuf, Decoder, EncodeBuf, Encoder},
    server::{Grpc, ServerStreamingService},
};

#[derive(Message)]
struct Input {
    #[prost(string, tag = "1")]
    method: String,
    #[prost(bytes = "vec", tag = "2")]
    data: Vec<u8>,
    #[prost(string, optional, tag = "4")]
    height: Option<String>,
}
#[derive(Message)]
struct Output {
    #[prost(bytes = "bytes", repeated, tag = "1")]
    frames: Vec<Bytes>,
    #[prost(int32, tag = "2")]
    code: i32,
    #[prost(string, tag = "3")]
    reason: String,
    #[prost(uint64, tag = "4")]
    height: u64,
}

struct Raw;
impl Encoder for Raw {
    type Item = Bytes;
    type Error = Status;
    fn encode(&mut self, item: Bytes, dst: &mut EncodeBuf<'_>) -> Result<(), Status> {
        dst.put(item);
        Ok(())
    }
}
impl Decoder for Raw {
    type Item = Bytes;
    type Error = Status;
    fn decode(&mut self, src: &mut DecodeBuf<'_>) -> Result<Option<Bytes>, Status> {
        Ok(Some(src.copy_to_bytes(src.remaining())))
    }
}
impl Codec for Raw {
    type Encode = Bytes;
    type Decode = Bytes;
    type Encoder = Self;
    type Decoder = Self;
    fn encoder(&mut self) -> Self {
        Raw
    }
    fn decoder(&mut self) -> Self {
        Raw
    }
}

type Job = (Input, oneshot::Sender<Output>);
struct Dispatch(mpsc::Sender<Job>, String);
impl ServerStreamingService<Bytes> for Dispatch {
    type Response = Bytes;
    type ResponseStream = tokio_stream::Iter<std::vec::IntoIter<Result<Bytes, Status>>>;
    type Future =
        Pin<Box<dyn Future<Output = Result<tonic::Response<Self::ResponseStream>, Status>> + Send>>;
    fn call(&mut self, r: tonic::Request<Bytes>) -> Self::Future {
        let sender = self.0.clone();
        let method = self.1.clone();
        Box::pin(async move {
            let height = r
                .metadata()
                .get("x-cosmos-block-height")
                .and_then(|v| v.to_str().ok())
                .map(str::to_owned);
            let input = Input {
                method,
                data: r.into_inner().to_vec(),
                height,
            };
            let (tx, rx) = oneshot::channel();
            sender
                .try_send((input, tx))
                .map_err(|_| Status::resource_exhausted("request queue full"))?;
            let out = tokio::time::timeout(Duration::from_secs(60), rx)
                .await
                .map_err(|_| Status::deadline_exceeded("application timeout"))?
                .map_err(|_| Status::unavailable("application stopped"))?;
            if out.code != 0 {
                return Err(Status::new(tonic::Code::from_i32(out.code), out.reason));
            }
            let frames = out.frames.into_iter().map(Ok).collect::<Vec<_>>();
            let mut response = tonic::Response::new(tokio_stream::iter(frames));
            if out.height != 0 {
                response.metadata_mut().insert(
                    "x-cosmos-block-height",
                    out.height
                        .to_string()
                        .parse()
                        .map_err(|_| Status::internal("invalid height"))?,
                );
            }
            Ok(response)
        })
    }
}
async fn handle(State(tx): State<mpsc::Sender<Job>>, req: Request<Body>) -> Response<Body> {
    let dispatch = Dispatch(tx, req.uri().path().to_owned());
    Grpc::new(Raw)
        .max_decoding_message_size(4 * 1024 * 1024)
        .server_streaming(dispatch, req)
        .await
        .map(Body::new)
}

struct Bridge {
    jobs: mpsc::Receiver<Job>,
    response: Option<oneshot::Sender<Output>>,
}
static BRIDGE: Mutex<Option<Bridge>> = Mutex::new(None);

#[unsafe(no_mangle)]
pub extern "C" fn grpc_listen(port: usize) -> usize {
    let Ok(port) = u16::try_from(port) else {
        return 0;
    };
    let Ok(mut guard) = BRIDGE.lock() else {
        return 0;
    };
    if guard.is_some() {
        return 0;
    }
    let Ok(listener) = std::net::TcpListener::bind(("127.0.0.1", port)) else {
        return 0;
    };
    let Ok(addr) = listener.local_addr() else {
        return 0;
    };
    if listener.set_nonblocking(true).is_err() {
        return 0;
    }
    let (tx, jobs) = mpsc::channel(8);
    let Ok(rt) = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
    else {
        return 0;
    };
    let task = std::thread::Builder::new()
        .name("grpc".into())
        .spawn(move || {
            rt.block_on(async move {
                let Ok(sock) = tokio::net::TcpListener::from_std(listener) else {
                    return;
                };
                let app = Router::new().fallback(handle).with_state(tx);
                let _ = axum::serve(sock, app).await;
            })
        });
    if task.is_err() {
        return 0;
    }
    *guard = Some(Bridge {
        jobs,
        response: None,
    });
    usize::from(addr.port())
}

/// # Safety
/// The Rattle caller provides a writable buffer of len bytes for this call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn grpc_receive(ptr: *mut u8, len: usize) -> usize {
    let Ok(mut guard) = BRIDGE.lock() else {
        return 0;
    };
    let Some(bridge) = guard.as_mut() else {
        return 0;
    };
    while let Some((request, tx)) = bridge.jobs.blocking_recv() {
        if tx.is_closed() {
            continue;
        }
        let n = request.encoded_len();
        if n == 0 || n > len {
            continue;
        }
        let mut dst = unsafe { std::slice::from_raw_parts_mut(ptr, len) };
        if request.encode(&mut dst).is_err() {
            continue;
        }
        bridge.response = Some(tx);
        return n;
    }
    0
}

/// # Safety
/// The Rattle caller provides len initialized bytes. No reference into the
/// caller's buffer is retained after decoding.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn grpc_respond(ptr: *const u8, len: usize) -> bool {
    let Ok(mut guard) = BRIDGE.lock() else {
        return false;
    };
    let Some(tx) = guard.as_mut().and_then(|b| b.response.take()) else {
        return false;
    };
    let Ok(out) = Output::decode(unsafe { std::slice::from_raw_parts(ptr, len) }) else {
        return false;
    };
    let _ = tx.send(out);
    true
}
