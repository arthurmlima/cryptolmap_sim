function out = cryptolmap_encrypt(img, model, varargin)
%CRYPTOLMAP_ENCRYPT Encrypt an 8-bit grayscale image with one of the two models.
%
%   out = cryptolmap_encrypt(img)                  % 'reference' model
%   out = cryptolmap_encrypt(img, 'board')         % bit-exact board model
%   out = cryptolmap_encrypt(img, 'board', 'DiffIcDelta', -1e-14)   % x0'' - 1e-14
%
% Models
%   'reference'  gcc implementation of the manuscript in IEEE double precision
%                (common/main.cpp): mu' = 128, mu'' = 256, dt = 10.
%   'board'      bit-exact model of the HW/SW board: PL = Vitis HLS model of
%                the FPGA kernel (cryptolmap_hls), PS = ARM code of
%                sw/appcpp/src run under qemu-aarch64 (board_exact/). Gives
%                the same cipher images as 'reference'.
%
% Options
%   'DiffIcDelta'  value added to x0'' (key-sensitivity test, e.g. -1e-14)
%
% Output struct (images are Height x Width uint8, as displayed by imshow)
%   plain, permuted, keystream (the "precipher"), cipher
%   position   1-based index, in the row-major flattened plain image, of every
%              pixel of the row-major flattened permuted image
%
% Requirements: Linux, g++, libcrypto++-dev (reference); see README.md for
% the board model.

if nargin < 2, model = 'reference'; end
p = inputParser;
addParameter(p, 'DiffIcDelta', 0);
parse(p, varargin{:});
opt = p.Results;
opt.model = char(model);

here = fileparts(mfilename('fullpath'));
[H, W] = size(img);
work = tempname;
mkdir(work);
cleanup = onCleanup(@() rmdir(work, 's'));
raw = fullfile(work, 'plain.raw');
fid = fopen(raw, 'w');
fwrite(fid, reshape(img', 1, []), 'uint8');      % row-major, like image.h
fclose(fid);

toimg = @(v) uint8(reshape(v, W, H)');

% MATLAB puts its own libraries (an older libstdc++) first in LD_LIBRARY_PATH
% and system() passes them on: Crypto++ (libcrypto++.so.8) then fails with
% "GLIBCXX_3.4.29 not found". Run the build and the models with the system
% libraries.
sysenv = 'env -u LD_LIBRARY_PATH';

switch lower(opt.model)
    case 'reference'
        build = fullfile(here, 'build');
        if ~isfolder(build), mkdir(build); end
        delta = sprintf('(%.17g)', opt.DiffIcDelta);
        tag = regexprep(delta, '[^0-9A-Za-z]', '_');
        exe = fullfile(build, ['reference_' tag]);
        if ~isfile(exe)
            cmd = sprintf('%s "%s" "%s" "%s" -DDIFF_IC_DELTA="%s"', sysenv, ...
                fullfile(here, 'build_reference.sh'), exe, build, delta);
            [st, log] = system(cmd);
            if st ~= 0, error('build failed:\n%s', log); end
        end
        mkdir(fullfile(work, 'Text'));
        [st, log] = system(sprintf('cd "%s" && %s "%s" plain.raw', work, sysenv, exe));
        if st ~= 0, error('reference encryption failed:\n%s', log); end
        rd = @(n) load(fullfile(work, 'Text', [n '.image']));
        out.plain = toimg(rd('plain'));
        out.permuted = toimg(rd('permuted'));
        out.keystream = toimg(rd('precipher'));
        out.cipher = toimg(rd('cipher'));
        out.position = rd('pixel_position') + 1;
    case 'board'
        script = fullfile(here, '..', 'board_exact', 'scripts', 'encrypt_board.sh');
        od = fullfile(work, 'out');
        [st, log] = system(sprintf('%s "%s" -d %.17g "%s" "%s"', sysenv, script, opt.DiffIcDelta, raw, od));
        if st ~= 0, error('board encryption failed:\n%s', log); end
        rdb = @(n, t) fread_all(fullfile(od, n), t);
        out.plain = toimg(rdb('plain.raw', 'uint8'));
        out.permuted = toimg(rdb('permuted.raw', 'uint8'));
        out.keystream = toimg(rdb('keystream.bin', 'uint8'));
        out.cipher = toimg(rdb('cipher.raw', 'uint8'));
        out.position = double(rdb('pixel_position.bin', 'int32')) + 1;
    otherwise
        error('unknown model "%s" (reference or board)', opt.model);
end
out.model = lower(opt.model);
end

function v = fread_all(path, type)
fid = fopen(path, 'r');
v = fread(fid, Inf, ['*' type]);
fclose(fid);
end
