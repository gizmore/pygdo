"use strict";

// Keep in sync with CHUNK_BYTES in ChunkUpload.py.
const gdoUploadChunkBytes = 512 * 1024;
let gdoActiveUploads = 0;

document.querySelectorAll('.gdo-flow-file input[type=file], input[type=file].gdo-flow-file').forEach(function(input) {
	const target = new URL(input.form ? input.form.action : window.location.href);
	target.pathname = target.pathname.replace(/\.html$/, '.json');
	target.searchParams.set('flowField', input.name);
	const status = document.getElementById('gdo-file-input-' + input.name);
	const preview = document.getElementById('gdo-file-preview-' + input.name);
	const progress = document.getElementById('gdo-file-progress-' + input.name);
	const meter = progress && progress.querySelector('progress');
	const percentLabel = progress && progress.querySelector('span');
	let pending = false;
	let failed = false;

	function setStatus(text) {
		if (status) {
			status.textContent = text;
		}
	}

	function setProgress(percent, state) {
		if (!progress || !meter || !percentLabel) {
			return;
		}
		progress.hidden = false;
		progress.dataset.state = state;
		meter.value = percent;
		percentLabel.textContent = percent + '%';
	}

	function setLoading(loading) {
		gdoActiveUploads += loading ? 1 : -1;
		const pane = document.getElementById('gdt-loading-pane');
		if (pane) {
			pane.classList.toggle('done', gdoActiveUploads === 0);
		}
	}

	function showPreview(file) {
		if (!preview) {
			return;
		}
		preview.replaceChildren();
		if (file.type && file.type.startsWith('image/')) {
			const image = document.createElement('img');
			const url = URL.createObjectURL(file);
			image.alt = file.name;
			image.onload = image.onerror = function() { URL.revokeObjectURL(url); };
			image.src = url;
			preview.appendChild(image);
		}
	}

	async function sendChunk(body) {
		for (let attempt = 0; ; attempt++) {
			let retryable = true;
			try {
				const response = await fetch(target, {method: 'POST', body, credentials: 'same-origin'});
				if (!response.ok) {
					retryable = response.status >= 500 || response.status === 408 || response.status === 429;
					throw new Error('HTTP ' + response.status);
				}
				const json = await response.json();
				if (!json || json.code !== 200 || !json.data || json.data.result !== 'success') {
					retryable = false;
					throw new Error('Unexpected upload response');
				}
				return;
			} catch (error) {
				if (!retryable || attempt >= 2) {
					throw error;
				}
				await new Promise(resolve => setTimeout(resolve, 300 * (2 ** attempt)));
			}
		}
	}

	if (input.form) {
		input.form.addEventListener('submit', function(event) {
			if (pending || failed) {
				event.preventDefault();
			}
		});
	}

	input.addEventListener('change', async function() {
		const file = input.files[0];
		if (!file) {
			return;
		}
		const maxBytes = Number(input.dataset.maxUploadBytes);
		if (maxBytes > 0 && file.size > maxBytes) {
			failed = true;
			input.value = '';
			if (progress) {
				progress.hidden = true;
			}
			setStatus('File too large: maximum ' + maxBytes.toLocaleString() + ' bytes. Select a smaller file.');
			return;
		}
		const upload = Array.from(crypto.getRandomValues(new Uint8Array(16)),
			byte => byte.toString(16).padStart(2, '0')).join('');
		const csrf = input.form && input.form.elements.namedItem('csrf');
		pending = true;
		failed = false;
		input.disabled = true;
		setLoading(true);
		setStatus(file.name);
		let percent = 0;
		setProgress(percent, 'uploading');
		try {
			let offset = 0;
			do {
				const next = Math.min(file.size, offset + gdoUploadChunkBytes);
				const body = new FormData();
				body.append(input.name, file.slice(offset, next), file.name);
				body.append('flowUpload', upload);
				body.append('flowOffset', String(offset));
				body.append('flowTotal', String(file.size));
				if (csrf) {
					body.append('flowCSRF', csrf.value);
				}
				await sendChunk(body);
				offset = next;
				percent = file.size ? Math.floor(100 * offset / file.size) : 100;
				setProgress(percent, 'uploading');
			} while (offset < file.size);
			showPreview(file);
			setProgress(100, 'complete');
			setStatus('Uploaded: ' + file.name);
		} catch (error) {
			failed = true;
			console.error('PyGDO file upload failed:', error);
			setProgress(percent, 'failed');
			setStatus('Upload failed: ' + file.name + ' — select the file again to retry.');
		} finally {
			// The file is already staged; don't send it again with the form.
			input.value = '';
			input.disabled = false;
			pending = false;
			setLoading(false);
		}
	});
});
