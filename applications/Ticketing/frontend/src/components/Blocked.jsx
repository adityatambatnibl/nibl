// Shown instead of the app when the person is not (yet) approved in IT Support.
export default function Blocked({ message }) {
  return (
    <div className="h-screen w-screen bg-gray-50 flex justify-center items-center p-4">
      <div className="bg-[#FBFBF9] w-full max-w-md rounded-2xl shadow-xl px-6 py-8 border border-gray-100 text-center">
        <img src={`${import.meta.env.BASE_URL}nrb-logo.jpg`} alt="NRB Industrial Bearings" className="h-10 object-contain mx-auto mb-3" />
        <h1 className="text-xl font-bold text-[#991B1B] mb-3">IT Support</h1>
        <p className="text-sm text-gray-700 mb-6">{message}</p>
        <a href="/" className="inline-block bg-[#991B1B] hover:bg-[#7f1616] text-white px-5 py-2 rounded-lg text-sm font-semibold">
          Back to the portal
        </a>
      </div>
    </div>
  );
}
