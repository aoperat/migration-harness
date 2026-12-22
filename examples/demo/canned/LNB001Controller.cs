// [가짜 예제] 데모에서 "백엔드 에이전트"가 만들었다고 가정하는 결과물입니다.
using Microsoft.AspNetCore.Mvc;

namespace Demo.Sample.Loan.Controllers.B
{
    [ApiController]
    [Route("api/LNB001")]
    public class LNB001Controller : ControllerBase
    {
        private readonly LNB001Service _service;

        public LNB001Controller(LNB001Service service) => _service = service;

        /// <summary>도서 대출 내역 조회</summary>
        [HttpPost("search")]
        public async Task<IActionResult> Search([FromBody] LNB001SearchDto dto)
            => Ok(await _service.SearchAsync(dto));
    }
}
