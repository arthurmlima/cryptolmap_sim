function plain = cryptolmap_decrypt(cipher, keystream, position)
%CRYPTOLMAP_DECRYPT Inverse of the encryption: bit-XOR with the keystream, then
% inverse permutation. Arguments as returned by cryptolmap_encrypt.
[H, W] = size(cipher);
flat = reshape(bitxor(cipher, keystream, 'uint8')', 1, []);
plain_flat = zeros(1, H*W, 'uint8');
plain_flat(position) = flat;
plain = reshape(plain_flat, W, H)';
end
